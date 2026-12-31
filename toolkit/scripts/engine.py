"""Blume 0.1 | offline evidence ledger. Pure data operations, no host or model access."""
import copy
import csv
import hashlib
import json
import re
import secrets
import sqlite3
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

MODES = ("quick", "standard", "deep", "persistent", "audit", "offline")
STATUS = ("verified", "corroborated", "unconfirmed", "disputed", "contradicted", "hypothesis", "unknown")
FIELDS = {
    "sources": ("title publisher url date origin text sha256", "file_sha256 language retrieved kind capture"),
    "claims": ("text status reason evidence", "replaces"),
    "entities": ("name kind", ""),
    "links": ("from to label date source", "locator"),
    "events": ("date text source", "locator"),
    "transactions": ("date payer payee kind cents source", "replaces locator"),
    "alternatives": ("text test", "source"),
    "reviews": ("reviewer independent finding source", "scope"),
    "watches": ("label owner query", ""),
    "checks": ("watch source checked", ""),
    "attempts": ("text outcome", "date"),
}
GROUPS = tuple(FIELDS)
MAX_TEXT = 8_000_000
ID = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,63}')
def require(ok, why):
    if not ok:
        raise ValueError(why)

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def digest(s):
    return hashlib.sha256(s.encode("utf-8") if isinstance(s, str) else s).hexdigest()

def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))

def clean(s, empty=False, maximum=5000):
    require(isinstance(s, str) and (empty or s.strip()) and len(s)<=maximum, "Missing, invalid or oversized text")
    require(not re.search(r'[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]',s), "Unsafe control character")
    s.encode("utf-8")

def valid_date(s):
    require(date.fromisoformat(s).isoformat()==s, "Use an ISO calendar date")

def new_case(title, question, privacy="private", mode="standard"):
    c = dict(schema=1, id="B"+secrets.token_hex(8), title=title, question=question, summary="",
             revision=0, privacy=privacy, mode=mode, next=[], history=[], **{k:[] for k in GROUPS})
    validate(c)
    return c

def active(rows):
    replaced = {row.get("replaces") for row in rows}
    return [r for r in rows if r["id"] not in replaced]

def _verify_record(group, r):
    need, extra = [set(t.split()) for t in FIELDS[group]]
    require(isinstance(r,dict) and need|{"id"} <= r.keys() <= need|extra|{"id"}, "Invalid fields in "+group)
    for k,v in r.items():
        if k not in ("evidence","cents","independent"):
            clean(v,k in ("url","date"), MAX_TEXT if k=="text" and group=="sources" else 12000)
    require(ID.fullmatch(r["id"]), "Invalid ID")
    for k in ("date","retrieved","checked"):
        if k in r and r[k]: valid_date(r[k])
    if group in ("transactions","events","links"): require(r["date"],"Dated record required")

def validate(c):
    require(type(c)==dict and set(c)==set(GROUPS)|set("schema id title question summary revision privacy mode next history".split()),"Bad case shape")
    require(c['schema']==1 and type(c['revision']) is int and c['revision']>=0 and ID.fullmatch(c['id']), "Bad case header")
    require(c['privacy'] in ('private','sealed') and c['mode'] in MODES, "Unknown case mode")
    clean(c["title"]); clean(c["question"]); clean(c["summary"],True,12000)
    require(isinstance(c["next"], list) and all(isinstance(c[k],list) for k in GROUPS),"Expected lists")
    for s in c["next"]: clean(s)
    require(isinstance(c["history"],list) and len(c["history"])==c["revision"],"Revision history mismatch")
    for i,h in enumerate(c["history"],1):
        require(h["revision"]==i and set(h)=={"revision","at","action"},"Bad history entry")
        clean(h["action"]); clean(h["at"])
    ids=set()
    for g in GROUPS:
        for r in c[g]:
            _verify_record(g,r)
            require(r["id"] not in ids,"Reused ID")
            ids.add(r["id"])
    src={r['id']:r for r in c['sources']}
    entities={r['id'] for r in c['entities']}
    for s in src.values():
        require(digest(s["text"])==s["sha256"],"Source text checksum mismatch")
        if "file_sha256" in s: require(re.fullmatch("[a-f0-9]{64}",s["file_sha256"]),"Bad file digest")
        if s["url"]:
            p=urlparse(s["url"])
            require(p.scheme in ("https","http") and p.hostname and not (p.username or p.password) and not re.search(r'\s|\\',s['url']),"Invalid source URL")
    for g in GROUPS:
        before={}; retired=set()
        for r in c[g]:
            if "source" in r: require(r["source"] in src,"Source missing")
            if "replaces" in r:
                old=r["replaces"]
                require(old in before and old not in retired,"Correction must replace an active earlier row")
                retired.add(old)
            before[r["id"]]=r
    for row in c['claims']:
        require(row['status'] in STATUS and isinstance(row["evidence"],list), "Invalid claim")
        origins=set(); fingerprints=set()
        for e in row["evidence"]:
            require(type(e)==dict and set(e)=={'source','quote','locator'} and e["source"] in src, "Citation is incomplete")
            clean(e['quote']);clean(e['locator'])
            s=src[e["source"]]
            require(e["quote"] in s["text"],"Quote not found in cited source")
            loc=re.fullmatch(r'p\. (\d+)',e['locator'])
            if re.match(r"^(?:p(?:age)?\.?\s*)\d",e['locator'],re.I):
                require(loc,"Use p. N for page references")
            if loc:
                pages=s["text"].split("\f")
                n=int(loc.group(1))
                require(0<n<=len(pages) and e["quote"] in pages[n-1],"Wrong page citation")
            origins.add(s['origin'].casefold().strip()); fingerprints.add(s['sha256'])
        if row["status"] not in ("unknown","hypothesis"):
            require(origins,"Claim needs evidence")
        if row["status"]=="disputed":
            require(len(fingerprints)>=2,"Dispute needs a record on each side")
        if row["status"]=="corroborated":
            require(min(len(origins),len(fingerprints))>=2,"Need separate origins and distinct records")
    for x in c['links']:
        require(x["from"] in entities and x["to"] in entities and x["from"]!=x["to"],"Missing or repeated endpoint")
    for x in c["transactions"]:
        require(type(x['cents']) is int and 0<abs(x['cents'])<2**52 and x["kind"] in ("employee","pac","corporate","other"),"Expected USD cents and a funding type")
    for x in c['reviews']: require(type(x["independent"]) is bool,"Review independence must be explicit")
    watches={w["id"] for w in c["watches"]}
    previous={}
    for x in c['checks']:
        require(x["watch"] in watches and x["checked"],"Watch missing")
        require(x['checked']>=previous.get(x['watch'],''),"Out-of-order watch")
        previous[x['watch']]=x['checked']
    require(len(canonical(c).encode())<32_000_000,"Case exceeds 32 MB")
    return c

def apply(c, patch):
    """Atomic append plus editable overview. Revision is a mandatory optimistic lock."""
    validate(c)
    require(isinstance(patch,dict) and patch.keys()<=set(GROUPS)|{"revision","summary","next","action","mode"},"Unexpected patch key")
    require(type(patch.get("revision")) is int and patch["revision"]==c["revision"], "Stale or missing revision. Reopen case.")
    out=copy.deepcopy(c)
    for k in ("summary","next","mode"):
        if k in patch: out[k]=copy.deepcopy(patch[k])
    if patch.get("reviews"):
        require(set(patch)<={"revision","action","reviews"},"Reviews require a separate checkpoint")
        for review in patch["reviews"]:
            require(review.get("scope")==str(c["revision"]),"Review the current revision")
    for g in GROUPS:
        rows=copy.deepcopy(patch.get(g,[]))
        require(type(rows) is list and all(type(r) is dict for r in rows),"Malformed rows")
        if g=="sources":
            for r in rows:
                require(type(r.get("text")) is str,"Expected source text")
                r.setdefault("sha256",digest(r["text"]))
        out[g].extend(rows)
    require(out!=c,"No change")
    out["revision"]+=1
    out['history'].append(dict(revision=out["revision"],at=now(),action=patch.get("action","Evidence update")))
    return validate(out)

def money(c):
    groups={k:0 for k in ("employee","pac","corporate","other")}
    rows=active(c["transactions"])
    for t in rows:
        groups[t["kind"]]+=t["cents"]
    return {"currency":"USD","net_cents":sum(groups.values()),"by_kind_cents":groups,
            "active_rows":len(rows),"replaced_rows":len(c["transactions"])-len(rows),
            "refund_cents":sum(-t["cents"] for t in rows if t["cents"]<0)}

def watch_log(c):
    src={r["id"]:r for r in c["sources"]}
    last={}; results=[]
    for x in c["checks"]:
        h=src[x["source"]]["sha256"]; w=x['watch']
        state="baseline" if w not in last else ("unchanged" if last[w]==h else "changed")
        results.append(dict(id=x["id"],watch=w,source=x["source"],state=state,alert=state=="changed"))
        last[w]=h
    return results

def reviewed(c):
    return any(r.get("independent") is True and r.get("scope")==str(c.get("revision",0)-1) for r in c.get("reviews",[]))

def source_groups(sources):
    """Group transitive declared-origin and identical-text matches; not an independence attestation."""
    sources=list(sources)
    parent=list(range(len(sources)))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    seen={}
    for i,s in enumerate(sources):
        for key in (("origin"," ".join(unicodedata.normalize("NFKC",s["origin"]).casefold().split())),
                    ("hash",s["sha256"])):
            if key in seen:
                parent[root(i)]=root(seen[key])
            else:
                seen[key]=i
    groups={}
    for i,s in enumerate(sources): groups.setdefault(root(i),[]).append(s)
    return list(groups.values())

def audit(c):
    validate(c)
    issues=[]; pending=[]
    effective=active(c['claims'])
    if not effective: issues.append("No findings yet")
    if not c['alternatives']: issues.append("Add a competing explanation and a way to test it")
    if not reviewed(c): issues.append("Independent counteranalysis outstanding")
    src={s["id"]:s for s in c["sources"]}
    for row in effective:
        if row["status"] in ("unconfirmed","unknown","disputed","hypothesis"): pending.append(row["id"])
        if row["status"]=="corroborated":
            cited={e["source"]:src[e["source"]] for e in row["evidence"]}
            if len(source_groups(cited.values()))<2:
                issues.append("Corroboration requires separate evidence families: "+row["id"])
                pending.append(row["id"])
    if any(not s['date'] for s in c["sources"]): issues.append("Some source dates are unknown")
    if any(not s.get("url") and not s.get("file_sha256") for s in c["sources"]): issues.append("Some sources lack a URL or file fingerprint")
    if c['privacy']=="sealed": issues.append("Sealed case. No export.")
    if not any(r['status'] in ('verified','corroborated','contradicted') for r in effective): issues.append("No supported conclusion")
    if c.get("mode")=="deep" and len({r["origin"].strip().casefold() for r in c['sources']})<2: issues.append("Deep review needs another origin")
    return dict(revision=c['revision'],issues=issues,unresolved=pending,ready_for_human_review=not issues,cleared_for_publication=False,
                counts={g:len(c[g]) for g in GROUPS},review_note="Labels and source independence require human review.")

def compare(a,b,*,consent=False):
    validate(a);validate(b)
    if consent or a["id"]!=b["id"]:
        require(consent and a["privacy"]==b["privacy"]=="private","Cross-case comparison disabled")
        matches={x['sha256'] for x in a["sources"]}&{x['sha256'] for x in b["sources"]}
        return dict(shared_source_ids=[(x['id'],y['id']) for x in a['sources'] for y in b['sources'] if x['sha256'] in matches and x['sha256']==y['sha256']])
    return {g:[r['id'] for r in b[g] if r['id'] not in {old['id'] for old in a[g]}] for g in GROUPS if a[g]!=b[g]} | {k:b[k] for k in ('mode','summary','next') if a[k]!=b[k]}

def _norm(s):
    return unicodedata.normalize('NFKC',s).casefold()

def search(c, query, limit=10):
    clean(query,maximum=300)
    q=_norm(query).strip(); results=[]
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("CREATE TABLE records (section TEXT,id TEXT,body TEXT,folded TEXT)")
        for g in GROUPS:
            for r in c[g]:
                body=" ".join(str(v) for v in r.values())
                db.execute('INSERT INTO records VALUES (?,?,?,?)',(g,r['id'],body,_norm(body)))
        for g,i,s,pos in db.execute("SELECT section,id,body,instr(folded,?) FROM records WHERE instr(folded,?)>0 LIMIT ?",(q,q,min(50,max(1,int(limit))))):
            results.append(dict(group=g,id=i,snippet=s[max(0,pos-70):pos+180]))
    db.close()
    return results

def registry(query="",limit=10):
    clean(query,True,300)
    path=Path(__file__).resolve().parent.parent/"assets"/"sources.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        tokens=_norm(query).split()
        def matches(q, text):
            return re.search(r"(?<!\w)"+re.escape(q), _norm(text)) is not None
        best=[]
        for r in csv.DictReader(f):
            if all(matches(t," ".join(r.values())) for t in tokens):
                score=sum(3*matches(t,r["name"])+matches(t,r["category"]) for t in tokens)
                best.append((-score,r["id"],r))
        return [r for score,i,r in sorted(best)][:min(max(int(limit),1),200)]
