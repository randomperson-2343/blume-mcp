"""Metadata, time alignment and evidence joins on one offline public-post set."""
from collections import defaultdict, Counter
from datetime import date, datetime
from hashlib import sha256
from statistics import median
import re

SPECS={
 "inventory":("List captured post keys with platform ID, UTC publication time and evidence locator.","","platform"),
 "metadata":("Inspect a post's declared language, client, visibility status, metrics, timestamps and URL.","key",""),
 "coverage":("Count captures versus distinct post IDs, time span and observed threads per platform.","",""),
 "metadata_gaps":("Identify absent context fields and missing capture dates without guessing values.","","platform"),
 "time_anomalies":("Flag edits before publication or captures earlier than the recorded content.","",""),
 "capture_delay":("Compute median and maximum recorded retrieval lag by platform and exclude negative lags.","",""),
 "capture_history":("Inspect ordered snapshots for one platform post ID, separating capture and publication.","key",""),
 "metric_changes":("Compare counter changes between consecutive timed captures of the same post ID.","key",""),
 "snapshot_conflicts":("Flag same platform ID with differing text, timestamps or public labels across captures.","",""),
 "source_receipt":("Match one post to file and normalized evidence digests and compare packet timestamp.","key",""),
 "language_mix":("Count declared language labels per platform with unknown coverage.","","platform"),
 "publishing_clients":("Group declared client software labels and missing client data by platform.","","platform"),
 "activity_windows":("Bin captured publication times into UTC windows, reporting distinct post and platform counts.","","hours platform"),
 "phrase_bursts":("Locate the densest sliding UTC interval for a phrase, counting unique platform post IDs.","query","hours"),
 "crosspost_delays":("Measure time from a selected post to matching normalized wording on other platforms.","key","hours"),
 "event_window":("Align a post with dated events and publication records by UTC calendar day. No causality inference.","key","days"),
 "payment_window":("Find current signed ledger rows near the post date, retaining refunds and payer types.","key","days"),
 "document_phrase":("Locate a phrase in a post and in dated offline document pages, including earlier versions.","key query",""),
 "edition_change":("Compare a phrase in two source editions with the post date. No authorship inference.","key query source_id source_b",""),
 "claim_citations":("Find ledger claims citing this post's source, distinguishing verbatim matches from source-only links.","key",""),
 "evidence_links":("Match links in posts to exact non-social source URLs, with publication dates.","","platform"),
 "traceline":("Trace one post to cited ledger entities, relationships and source locators. Joins use explicit URLs or IDs.","key",""),
}
_ARGS=dict(key="p1",query="sample",source_id="S2",source_b="S3")
EXAMPLES={n:{k:_ARGS[k] for k in s[1].split()} for n,s in SPECS.items()}

def ref(p):
    return {k:p[k] for k in ("key","platform","post_id","at","locator","source_id")}

def dt(s):return datetime.fromisoformat(s.replace("Z","+00:00"))
def norm(s):return " ".join(s.casefold().split())
def digest(s):return sha256(s.encode()).hexdigest()

def grouped(rows,fn):
    g=defaultdict(list)
    for p in rows:g[fn(p)].append(p)
    return g

def identity(p):return p["platform"],p["post_id"]
def run(name,args,posts,case):
    pool=[p for p in posts if "platform" not in args or args["platform"].casefold()==p["platform"]]
    bykey={p["key"]:p for p in posts}
    a=bykey[args["key"]] if "key" in args else None
    if name=="inventory":return [ref(p) for p in pool]
    if name=="metadata":
        return [ref(a)|{k:a[k] for k in ("captured","edited","author","client","language","status","url","metrics","thread")}]
    if name=="coverage":
        return [dict(platform=k,captures=len(g),distinct_ids=len(set(map(identity,g))),first=g[0]["at"],last=g[-1]["at"],
                     threads=len({p["thread"] for p in g if p["thread"]}),timed_captures=sum(bool(p["captured"]) for p in g))
                for k,g in grouped(pool,lambda p:p["platform"]).items()]
    if name=="metadata_gaps":
        out=[]
        for p in pool:
            missing=[k for k in ("url","captured","thread","language","client","metrics") if not p[k]]
            if missing:out.append(ref(p)|dict(missing=missing))
        return out
    if name=="time_anomalies":
        out=[]
        for p in pool:
            for x,y in (("edited","at"),("captured","at"),("captured","edited")):
                if p[x] and p[y] and p[x]<p[y]:out.append(ref(p)|{"earlier":x,"later":y,x:p[x],y:p[y]})
        return out
    if name=="capture_delay":
        out=[]
        for k,g in grouped(pool,lambda p:p["platform"]).items():
            lags=[int((dt(p["captured"])-dt(p["at"])).total_seconds()) for p in g if p["captured"]>=p["at"]]
            out.append(dict(platform=k,n=len(lags),excluded=len(g)-len(lags),median_seconds=median(lags) if lags else None,
                            maximum_seconds=max(lags,default=None)))
        return out
    if name in ("capture_history","metric_changes"):
        g=sorted((p for p in pool if identity(p)==identity(a)),key=lambda p:p["captured"] or "~")
        if name=="capture_history":
            return [ref(p)|dict(captured=p["captured"],status=p["status"],text_sha256=digest(p["text"]),edited=p["edited"]) for p in g]
        return [dict(previous=x["key"],current=y["key"],observed_from=x["captured"],observed_to=y["captured"],
                     changes={k:y["metrics"][k]-x["metrics"][k] for k in x["metrics"].keys() & y["metrics"].keys()})
                for x,y in zip(g,g[1:]) if x["captured"] and x["captured"]<y["captured"] and y["metrics"].keys() & x["metrics"].keys()]
    if name=="snapshot_conflicts":
        out=[]
        for _,g in grouped(pool,identity).items():
            diffs=[k for k in ("at","text","author","thread","url") if len({p[k] for p in g if p[k]})>1]
            if diffs:out.append(ref(g[0])|dict(changed=diffs,captures=len(g),sample_keys=[x["key"] for x in g[:5]]))
        return out
    sources={s["id"]:s for s in case["sources"]}
    if name=="source_receipt":
        import json
        from social_import import stamp
        s=sources[a["source_id"]]
        raw=stamp(json.loads(s.get("capture","{}")).get("retrieved_utc",""))
        return [ref(a)|dict(original_sha256=s.get("file_sha256"),source_text_sha256=digest(s["text"]),
            origin=s["origin"][:160],captured=a["captured"],packet_time=raw,time_matches=raw==a["captured"] if raw else None)]
    if name in ("language_mix","publishing_clients"):
        field="language" if name=="language_mix" else "client"
        return [{"platform":k,field:v or None,"captures":n} for (k,v),n in Counter((p["platform"],p[field]) for p in pool).most_common()]
    hours=args.get("hours",1)
    if name=="activity_windows":
        window=hours*3600
        groups=grouped(pool,lambda p:int(dt(p["at"]).timestamp())//window*window)
        from datetime import timezone
        return [dict(start_utc=datetime.fromtimestamp(t,timezone.utc).isoformat(),hours=hours,captures=len(g),
                distinct_ids=len(set(map(identity,g))),platforms=len({p["platform"] for p in g})) for t,g in groups.items()]
    q=norm(args.get("query",""))
    if name=="phrase_bursts":
        g=[p for p in pool if q in norm(p["text"])]
        left=0; active=Counter(); peak=0; best=None
        for i,p in enumerate(g):
            active[identity(p)]+=1
            while (dt(p["at"])-dt(g[left]["at"])).total_seconds()>=hours*3600:
                t=identity(g[left]);active[t]-=1
                if not active[t]:del active[t]
                left+=1
            if len(active)>peak:
                peak=len(active); best=dict(first=g[left]["key"],last=p["key"],first_at=g[left]["at"],last_at=p["at"],
                    distinct_ids=peak,hours=hours,observed_total=len(g))
        return [best] if best else []
    if name=="crosspost_delays":
        text=norm(a["text"]);out=[]
        for p in pool:
            if p["platform"]==a["platform"] or not text or norm(p["text"])!=text:continue
            lag=int((dt(p["at"])-dt(a["at"])).total_seconds())
            if "hours" not in args or abs(lag)<=hours*3600:out.append(ref(p)|dict(seconds_from_anchor=lag))
        return out
    docs=[s for s in case["sources"] if s.get("kind")!="public social records"]
    if name=="evidence_links":
        urls=grouped((s for s in docs if s["url"]),lambda s:s["url"])
        return [ref(p)|dict(documents=len(urls[url]),first_ids=[s["id"] for s in urls[url][:5]],
                            url=url) for p in pool for url in p["links"] if url in urls]
    day=date.fromisoformat(a["at"][:10])
    def delta(d):return (date.fromisoformat(d)-day).days if d else None
    if name in ("event_window","payment_window"):
        from engine import active
        rows=[]
        if name=="payment_window":
            for t in active(case["transactions"]):
                rows.append(dict(id=t["id"],date=t["date"],source=t["source"],kind=t["kind"],cents=t["cents"],
                                 payer=t["payer"][:128],payee=t["payee"][:128]))
        else:
            rows=[dict(id=e["id"],date=e["date"],kind="event",source=e["source"],excerpt=e["text"][:160]) for e in case["events"]]
            rows.extend(dict(id=s["id"],date=s["date"],kind="publication",excerpt=s["title"][:160]) for s in docs if s["date"])
        return sorted([x|dict(days_from_post=delta(x["date"])) for x in rows if abs(delta(x["date"]))<=args.get("days",7)],key=lambda x:x["date"])
    if name in ("document_phrase","edition_change"):
        def scan(s):
            pages=[];hits=0;sample=""
            for n,txt in enumerate(s["text"].split("\f"),1):
                txt=norm(txt);idx=txt.find(q)
                if idx<0:continue
                hits+=txt.count(q)
                if len(pages)<12:pages.append(n)
                if not sample:sample=txt[max(0,idx-40):idx+len(q)+50]
            return dict(id=s["id"],date=s["date"],days_from_post=delta(s["date"]),occurrences=hits,
                        first_pages=pages,normalized_sample=sample,post_contains=q in norm(a["text"]))
        if name=="document_phrase":
            return [r for r in (scan(s) for s in docs) if r["occurrences"] and r["post_contains"]]
        x,y=[scan(sources[args[k]]) for k in ("source_id","source_b")]
        if x["id"]==y["id"]:raise ValueError
        return [dict(first=x,second=y,occurrence_change=y["occurrences"]-x["occurrences"],order="as supplied")]
    if name=="claim_citations":
        from engine import active
        return [dict(claim_id=c["id"],status=c["status"],locator=e["locator"][:160],quote=e["quote"][:160],
                     exact_quote_in_post=e["quote"] in a["text"]) for c in active(case["claims"]) for e in c["evidence"] if e["source"]==a["source_id"]]
    if name=="traceline":
        linked={s["id"] for s in docs if s["url"] and s["url"] in a["links"]}
        return [dict(edge_id=e["id"],source=e["source"],locator=e.get("locator","")[:160],left=e["from"],right=e["to"],
                     label=e["label"][:120],basis="exact URL" if e["source"] in linked else "same source, verify post locator")
                for e in case["links"] if e["source"] in linked or e["source"]==a["source_id"]]
    raise KeyError(name)
