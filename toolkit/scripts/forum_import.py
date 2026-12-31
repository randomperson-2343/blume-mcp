"""Offline expansion of public HN and Bluesky response packets. No URL resolution."""
import html
import re
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qs
import social_import as social

def check(ok):
    if not ok: raise ValueError("Unrecognized public discussion snapshot")

def number(value):
    check(re.fullmatch(r"[1-9][0-9]{0,18}",str(value)))
    return str(value)

def hackernews(doc,u):
    match=re.fullmatch(r"/api/v1/items/([1-9][0-9]*)",u.path) if u.netloc=="hn.algolia.com" else None
    single=re.fullmatch(r"/v0/item/([1-9][0-9]*)\.json",u.path) if u.netloc=="hacker-news.firebaseio.com" else None
    if match or single:
        check(number(doc["id"])==(match or single)[1])
        queue=[(doc,"")]
    else:
        check(u.netloc=="hn.algolia.com" and u.path=="/api/v1/search_by_date" and isinstance(doc["hits"],list))
        queue=[(d,"") for d in reversed(doc["hits"])]
    count=0
    while queue:
        count+=1
        check(count<=5000)
        d,thread=queue.pop()
        n=number(d.get("id",d.get("objectID")))
        parent=d.get("parent_id") or d.get("parent")
        if not thread:
            if d.get("story_id"): thread=number(d["story_id"])
            elif not parent: thread=n
        if match:
            queue.extend((child,thread) for child in reversed(d.get("children") or []))
        if d.get("deleted") or d.get("dead"): continue
        at=d.get("created_at","")
        epoch=d.get("time",d.get("created_at_i"))
        if not at and epoch is not None:
            check(type(epoch) is int and 0<=epoch<253402300800)
            at=datetime.fromtimestamp(epoch,timezone.utc).isoformat().replace("+00:00","Z")
        body=d.get("text") or d.get("comment_text") or d.get("story_text") or ""
        text=" ".join(html.unescape(re.sub("<[^>]{1,500}>"," ",part)) for part in (d.get("title"),body) if part).strip()
        if not text: continue
        link=d.get("url") or ""
        links=social.extract_links(text)
        if link.startswith(("https://","http://")): links.insert(0,link)
        score=d.get("points",d.get("score"))
        yield dict(platform="forum",key="hn"+n,post_id="hn:"+n,thread="hn:"+thread if thread else "",
                   text=text,at=at,author=d.get("by") or d.get("author") or "",
                   url="https://news.ycombinator.com/item?id="+n,
                   links=links[:32],locator="HN item "+n,metrics={"score":score} if type(score) is int else {},
                   reply_to="hn"+number(parent) if parent else "")

def packet_rows(sid,url,raw,captured,prefix=""):
    u=urlsplit(url)
    check(u.scheme=="https" and not u.fragment)
    doc=social.decode(raw)
    if sid=="R130":
        rows=list(hackernews(doc,u))
    else:
        check(sid=="R131" and u.netloc=="public.api.bsky.app" and isinstance(doc["posts"],list))
        check(u.path in ["/xrpc/app.bsky.feed."+x for x in ("getPosts","getQuotes","searchPosts")])
        if u.path.endswith(".getPosts"):
            check([p["uri"] for p in doc["posts"]]==parse_qs(u.query)["uris"])
        rows=[]
        check(len(doc["posts"])<=20)
        for i,p in enumerate(doc["posts"]):
            for row in social.bsky({"thread":{"post":p}}):
                rows.append(dict(row,locator=f"posts[{i}]"))
    if not rows: return []
    return social.convert(social.encode(rows).encode(),"json",captured=captured,prefix=prefix)

def meta_rows(raw,fmt,captured="",prefix=""):
    """Only operator-selected public posts. Do not supply account or inbox archives."""
    check(fmt in ("facebook","instagram"))
    doc=social.decode(raw)
    posts=doc["data"] if isinstance(doc,dict) else doc
    check(isinstance(posts,list) and 0<len(posts)<=5000)
    rows=[]
    for i,d in enumerate(posts):
        check(isinstance(d,dict) and not d.get("is_private") and not d.get("private"))
        check(not {"sender","recipient","recipients","messages","participants","to","conversation"}.intersection(d))
        privacy=d.get("privacy","public")
        if isinstance(privacy,dict): privacy=privacy.get("value")
        check(str(privacy).lower() in ("public","everyone") and str(d.get("visibility","public")).lower()=="public")
        ident=str(d["id"])
        check(re.fullmatch(r"[0-9]{1,25}(?:_[0-9]{1,25})?",ident))
        fb=fmt=="facebook"
        rows.append(dict(platform=fmt,key=("fb" if fb else "ig")+ident,post_id=ident,
                         text=d["message" if fb else "caption"],locator=f"public post {ident}",
                         at=re.sub(r"([+-]\d\d)(\d\d)$",r"\1:\2",d["created_time" if fb else "timestamp"]),
                         url=d.get("permalink_url" if fb else "permalink","")))
    return social.convert(social.encode(rows).encode(),"json",captured=captured,prefix=prefix)
