"""Bounded public collection on staging only. No vaults, agents, model calls or scheduler."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import uuid4
import collector as c
from evidence_packet import load_bytes, MAX_PACKET

CAP = 24
MAX_ATTEMPTS = 60
MAX_TOTAL = 128_000_000
MAX_ROUNDS = 12
PLAN = "blume.public-plan.v1"
need = c.need


def encode(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def digest(x):
    return hashlib.sha256(encode(x)).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def request_key(spec):
    return digest([spec["adapter"],spec["method"],spec["url"],spec.get("body")])


def safe_read(p,limit):
    need(not p.is_symlink() and p.is_file() and 0 < p.stat().st_size <= limit,"Invalid staging file")
    with p.open("rb") as f:
        data=f.read(limit+1)
    need(len(data)<=limit,"Staging file too large")
    return data


def write(p,value):
    # Every run gets a private, exclusive directory. Nothing is overwritten.
    data=encode(value)
    with os.fdopen(os.open(p,os.O_EXCL|os.O_CREAT|os.O_WRONLY,0o600),"wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def prepare(items, rounds=1, interval_minutes=15):
    need(type(rounds) is int and 1<=rounds<=MAX_ROUNDS and
         type(interval_minutes) is int and 15<=interval_minutes<=1440,"Check run limits")
    need(type(items) is list and 1<=len(items)<=CAP,"Use 1 to 24 inputs")
    seen=set()
    specs=[]
    for row in items:
        need(type(row) is dict and {"resource","term"}<=row.keys()<=
             {"resource","term","mode","page","pages"},"Invalid input keys")
        sid=row["resource"]
        term=row["term"]
        mode=row.get("mode","api")
        start=row.get("page",1)
        count=row.get("pages",1)
        need(type(sid) is str and re.fullmatch(r"R[0-9]{3}(?:-[a-z]+)?",sid)
             and type(term) is str and term.isprintable() and 0<len(term)<=1500 and term.strip()
             and mode in ("api","document") and type(start) is type(count) is int
             and 1<=count<=5 and 1<=start<=start+count-1<=50,
             "Invalid public identifier, mode or page range")
        direct=mode=="document"
        need((not direct or (count==start==1 and "-" not in sid)) and
             (direct or c.route_for(sid) or sid=="R121"),"Unsupported public adapter")
        # A URL can be a legitimate query only on explicit archive or document routes.
        need(not re.search(r"(?i)(?:^|[?&\s])(api[_-]?key|access_token|password|token|auth|signature|secret)\s*=",term),
             "Remove credentials before staging")
        local=set()
        for page in range(start,start+count):
            spec=c.build(sid,term,page,direct)
            key=request_key(spec)
            need(key not in local,"This source does not support numbered pages")
            need(len(spec["url"])<=1500,"Encoded URL is too long for verified evidence")
            local.add(key)
            target=digest([spec["method"],spec["url"],spec.get("body")])
            if target not in seen:
                specs.append(spec)
                seen.add(target)
    need(1<=len(specs)<=CAP and len(specs)*rounds<=MAX_ATTEMPTS,"Reduce pages or rounds")
    return {"schema":PLAN,"items":items,"rounds":rounds,"interval_minutes":interval_minutes,
            "requests":specs}


def review(plan):
    body=[f"{len(plan['requests'])} requests per round, {plan['rounds']} round(s)."]
    if plan["rounds"]>1:
        body.append(f"{plan['interval_minutes']} minutes between rounds. Leave the local process open.")
    for n,s in enumerate(plan["requests"],1):
        auth=c.AUTH_ENV.get(s.get("auth"),"")
        body.append(f"{n}. {s['adapter']} {s['method']} {s['url']}")
        if s.get("direct"):body.append("   Also check publisher /robots.txt before download.")
        if s.get("body"):body.append("   "+encode(s["body"]).decode())
        if auth:body.append("   Local access setting: "+auth)
    return "\n".join(body)


def fetch_previous(folder,plan):
    old=json.loads(safe_read(folder/"plan.json",256_000))
    need(plan==old,"Plan changed. Start a new run.")
    prior={}
    # Only immutable receipts in this exact plan folder. Ignore incomplete captures.
    files=sorted(f for f in folder.iterdir() if re.fullmatch(r"[0-9]{6}\.receipt",f.name))
    need(len(files)<=MAX_ATTEMPTS,"Invalid receipt count")
    expected={request_key(s):s for s in plan["requests"]}
    for file in files:
        rec=json.loads(safe_read(file,4096))
        key=rec["request_id"]
        need(key in expected and rec["status"] in ("failed","skipped","new","changed","unchanged"),"Invalid receipt")
        if rec["status"] in ("failed","skipped"):continue
        name=rec["packet"]
        need(type(name) is str and re.fullmatch(r"[0-9]{6}\.blumeevidence",name),"Invalid packet")
        p,_=load_bytes(safe_read(folder/name,MAX_PACKET))
        need(key==digest([p["adapter"],p["method"],p["requested_url"],p["request_body"]]) and
             p["file_sha256"]==rec["file_sha256"],"Packet mismatch")
        prior[key]=(folder/name,p["file_sha256"],p["response_headers"]["Last-Modified"])
    return prior


def result_count(raw,kind):
    # Missing/unknown layout stays unknown. An empty result is different from a failed lookup.
    if kind!="json":return None
    v=json.loads(raw)
    if isinstance(v,dict):
        if isinstance(v.get("data"),dict):v=v["data"]
        if isinstance(v.get("message"),dict):v=v["message"]
        if isinstance(v.get("esearchresult"),dict):v=v["esearchresult"]
        for k in ("results","hits","posts","items","idlist","studies","data","filingsList"):
            if isinstance(v.get(k),list):return len(v[k])
    if isinstance(v,list):return len(v)
    return None


def record_index(sid,raw):
    """Only stable source-assigned IDs, scoped to this response window. Never return source text."""
    handlers={
        "R008":("results","document_number"),"R011":("results","candidate_id"),
        "R013":("results","sub_id"),"R014":("results","filing_uuid"),
        "R020":("results","generated_internal_id"),"R024":("data","id"),
        "R071":("message.items","DOI"),"R072":("results","id"),
        "R074":("studies","protocolSection.identificationModule.nctId"),
        "R118":("vulnerabilities","cveID"),"R120":("data","id"),
        "R122":("posts","no"),"R130":("hits","objectID"),
        "R130-comments":("hits","objectID"),"R131":("posts","uri"),
        "R131-quotes":("posts","uri"),"R131-post":("posts","uri")}
    if sid not in handlers:return None
    def pick(row,field):
        for part in field.split("."):
            if not isinstance(row,dict):return None
            row=row.get(part)
        return row
    field,key=handlers[sid]
    rows=pick(json.loads(raw),field)
    if not isinstance(rows,list) or len(rows)>10000:return None
    index={}
    for r in rows:
        k=pick(r,key)
        if type(k) not in (str,int) or not str(k) or k in index:return None
        index[k]=digest(r)
    return index


def compare_window(sid,previous,raw):
    current=record_index(sid,raw)
    if current is None:return None
    _,before=load_bytes(safe_read(previous,MAX_PACKET))
    old=record_index(sid,before)
    if old is None:return None
    return {"entered":len(current.keys()-old.keys()),"left_window":len(old.keys()-current.keys()),
            "row_changed":sum(old[k]!=current[k] for k in old.keys()&current.keys())}


def failure(exc):
    s=str(exc)
    if isinstance(exc,c.CollectionError):
        m=re.match(r"Publisher returned HTTP ([0-9]{3})\b",s)
        if m:return "http_"+m[1]
        if "credential/contact required" in s:return "access_unavailable"
        if "robots" in s:return "publisher_policy"
        return "unavailable_or_invalid"
    if isinstance(exc,OSError):return "storage_error"
    return "validation_failed"


def execute(plan,parent,approve,previous=None,*,before_request=None,on_complete=None):
    # Rebuild every route before showing it. Incoming JSON never supplies a fetchable spec.
    expected=prepare(plan["items"],plan["rounds"],plan["interval_minutes"])
    need(plan==expected,"Rebuild collection plan")
    plan=expected
    need(parent.is_dir() and not parent.is_symlink(),"Select a local staging directory")
    if approve(review(plan)) is not True:return {"status":"cancelled"}
    prior={}
    if previous is not None:
        need(previous.is_dir() and not previous.is_symlink(),"Invalid baseline")
        prior=fetch_previous(previous,plan)
    dest=parent/("blume-"+uuid4().hex)
    dest.mkdir(mode=0o700)
    write(dest/"plan.json",plan)
    rows=[]
    total=0
    blocked=set()
    next_time={}
    last={}
    try:
        for cycle in range(1,plan["rounds"]+1):
            if cycle>1:
                if len(blocked)==len({urlsplit(x["url"]).hostname for x in plan["requests"]}):break
                time.sleep(plan["interval_minutes"]*60)
            for i,s in enumerate(plan["requests"],1):
                n=len(rows)+1
                host=urlsplit(s["url"]).hostname
                key=request_key(s)
                row={"number":n,"round":cycle,"request":i,"request_id":key,"adapter":s["adapter"]}
                old=prior.get(key)
                if host in blocked:
                    row.update(status="skipped",reason="provider_stopped")
                elif total+c.MAX_BYTES>MAX_TOTAL:
                    row.update(status="skipped",reason="byte_budget")
                else:
                    wait=next_time.get(host,0)-time.monotonic()
                    if wait>0:time.sleep(wait)
                    spec=dict(s)
                    if old and s["resource_id"]=="R122" and old[2]:
                        spec["if_modified_since"]=old[2]
                    try:
                        try:
                            if before_request is not None:
                                before_request(spec)
                            pkt=c.collect(spec)
                        except c.CollectionError as exc:
                            if not old or not isinstance(exc,getattr(c,"NotModified",())):raise
                            pkt=None
                        if pkt is not None:
                            total+=pkt["byte_length"]
                            checked,raw=load_bytes(encode(pkt))
                            need(key==digest([checked["adapter"],checked["method"],checked["requested_url"],
                                              checked["request_body"]]),"Unexpected provider request")
                            num=result_count(raw,pkt["media_type"])
                            if num is not None:row["result_count"]=num
                        same=pkt is None or (old and old[1]==pkt["file_sha256"])
                        status="unchanged" if same else "changed" if old else "new"
                        if status=="changed":
                            delta=compare_window(s["adapter"],old[0],raw)
                            if delta is not None:row["window_delta"]=delta
                        if same and old[0].parent==dest:
                            path=old[0]
                        else:
                            if pkt is None:pkt,_=load_bytes(safe_read(old[0],MAX_PACKET))
                            path=dest/f"{n:06d}.blumeevidence"
                            c.save_packet(pkt,path)
                            # Verify bytes from disk before publishing a success receipt.
                            saved,_=load_bytes(safe_read(path,MAX_PACKET))
                            need(saved==pkt,"Save verification failed")
                            prior[key]=(path,pkt["file_sha256"],pkt["response_headers"]["Last-Modified"])
                        row.update(status=status,packet=path.name,file_sha256=prior[key][1])
                        if old:row["previous_sha256"]=old[1]
                    except Exception as exc:
                        reason=failure(exc)
                        row.update(status="failed",reason=reason)
                        # A denied or rate-limited route is never retried through a sibling adapter.
                        if reason not in ("http_404","http_410"):blocked.add(host)
                    finally:
                        next_time[host]=time.monotonic()+max(2,s.get("min_interval",0),11 if s["resource_id"] in ("R122","R121") else 0)
                row["checked_utc"]=utc()
                write(dest/f"{n:06d}.receipt",row)
                rows.append(row)
                last[key]=row
            if total+c.MAX_BYTES>MAX_TOTAL:break
    except KeyboardInterrupt:
        write(dest/"interrupted.json",{"completed":len(rows),"stopped":utc()})
        raise
    counts=Counter(r["status"] for r in rows)
    complete=len(rows)==len(plan["requests"])*plan["rounds"]
    summary={"status":"complete" if complete and not counts["failed"] and not counts["skipped"] else "partial",
             "plan_id":digest(plan),"attempts":len(rows),"counts":dict(counts),"bytes_received":total,
             "empty_responses":sum(r.get("result_count")==0 for r in rows),
             "latest":[{k:v for k,v in r.items() if k not in {"packet","request_id"}} for r in last.values()]}
    write(dest/"summary.json",summary)
    if on_complete is not None:
        on_complete(dest,summary)
    return summary


def replay(folder):
    raw=json.loads(safe_read(folder/"plan.json",256_000))
    plan=prepare(raw["items"],raw["rounds"],raw["interval_minutes"])
    need(plan==raw,"Plan differs from current routes")
    return plan


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():return 2
    print("Public staging only. No private information, login or paid access. Use Ctrl+C to stop.")
    old=None
    choice=input("New plan or recheck a previous run? [new/recheck] ").strip()
    need(choice in ("new","recheck"),"Choose new or recheck")
    if choice=="recheck":
        old=Path(input("Previous staging run folder: ").strip())
        plan=replay(old)
    else:
        items=[]
        while len(items)<CAP:
            sid=input("Resource ID (blank to finish): ").strip()
            if not sid:break
            term=input("Public term, ID or permitted file URL: ").strip()
            direct=term.startswith("https://") and sid not in ("R083","R105")
            count=1 if direct else int(input("Number of pages [1]: ") or 1)
            items.append(dict(resource=sid,term=term,mode="document" if direct else "api",pages=count))
        rounds=int(input("Number of rounds [1]: ") or 1)
        interval=int(input("Minutes between rounds [15]: ") or 15) if rounds>1 else 15
        plan=prepare(items,rounds,interval)
    parent=Path(input("Local staging folder: ").strip())
    def approve(text):
        print(text)
        return input("Confirm terms and no cost. Type COLLECT to run this exact plan: ")=="COLLECT"
    print(json.dumps(execute(plan,parent,approve,old),indent=2))
    return 0


if __name__=="__main__":
    try:sys.exit(main())
    except (Exception,KeyboardInterrupt):
        sys.exit("Stopped. Check input, provider access and staging folder. Prior receipts are retained.")
