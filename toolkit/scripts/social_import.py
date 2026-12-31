"""Offline normalization of authorized public material. No URL fetches or file access."""
from datetime import datetime,timezone
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import urlsplit,parse_qs
import csv,io,json,re

SCHEMA="blume.public-posts.v1"
KINDS={"R122":"4chan","R123":"mastodon","R124":"bluesky"}
FIELDS={"key","post_id","platform","thread","author","at","captured","url","text","reply_to",
        "quote_of","repost_of","edit_of","refs","links","media","tags","mentions","language",
        "client","edited","metrics","status","visibility","locator"}
ID=r"[a-zA-Z0-9_][a-zA-Z0-9_:./-]{0,127}"
def check(ok):
    if not ok: raise ValueError("Invalid social record. Check format, IDs, public scope, dates and limits.")

def unique(pairs):
    obj=dict(pairs)
    check(len(obj)==len(pairs))
    return obj

def decode(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:check(False))

def stamp(value):
    if value=="": return ""
    check(isinstance(value,str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:\d\d)",value))
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def epoch(n):
    check(type(n) in (float,int) and 0<n<4102444800)
    return datetime.fromtimestamp(n,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def value(s,n):
    check(isinstance(s,str) and len(s)<=n and not re.search(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]',s))
    return s

def link(s):
    value(s,1024)
    u=urlsplit(s)
    check(u.scheme in ("http","https") and u.hostname and u.netloc==u.hostname and "." in u.hostname
          and not re.search(r"[\s\\]",s) and not any(re.search(r"token|api.?key|password|secret|signature|^sig$|^key$|authorization",k,re.I) for k in parse_qs(u.query,keep_blank_values=True)))
    return s

def extract_links(text):
    links=[]
    for s in re.findall(r'https?://[^\s<>"\x27]+',text):
        try: links.append(link(s.rstrip(".,);!?]")))
        except ValueError: continue
    return list(dict.fromkeys(links))[:32]

def normalize(d,i):
    check(isinstance(d,dict) and d.keys()<=FIELDS and d.get("visibility","public")=="public")
    p={k:value(d.get(k,""),n) for k,n in {
        "platform":48,"post_id":128,"thread":128,"author":128,"text":16000,"language":32,"client":100,
        "locator":160,"status":32,"key":128,"reply_to":128,"quote_of":128,"repost_of":128,"edit_of":128}.items()}
    p["platform"]=p["platform"].lower()
    check(re.fullmatch(r"[a-z0-9][a-z0-9._-]*",p["platform"]) and p["post_id"].strip())
    for k in ("key","reply_to","quote_of","repost_of","edit_of"):
        check(re.fullmatch(ID,p[k]) or (k!="key" and p[k]==""))
    for k in ("at","captured","edited"):p[k]=stamp(d.get(k,""))
    check(p["at"] and p["status"] in ("","observed","unavailable","removed","corrected"))
    p["status"]=p["status"] or "observed"
    p["locator"]=p["locator"] or f"posts[{i}]"
    p["url"]=link(d["url"]) if d.get("url") else ""
    if p["author"].casefold() in ("anonymous","anon","[deleted]","[removed]") or p["platform"] in ("4chan","4channel","4chan.org","4channel.org"):
        p["author"]=""
    p["metrics"]=d.get("metrics",{})
    check(type(p["metrics"]) is dict and p["metrics"].keys()<={"likes","replies","quotes","reposts","views","score","bookmarks"}
          and all(type(v) is int and -(10**15)<v<10**15 and (k=="score" or v>=0) for k,v in p["metrics"].items()))
    for field,n in (("refs",128),("links",1024),("media",64),("tags",100),("mentions",100)):
        vs=d.get(field,extract_links(p["text"]) if field=="links" else [])
        check(type(vs) is list and len(vs)<=32)
        p[field]=list(dict.fromkeys(value(x,n) for x in vs))
        check(all(p[field]))
    check(all(re.fullmatch(ID,x) for x in p["refs"]))
    check(all(re.fullmatch("[0-9a-f]{64}",x) for x in p["media"]))
    for x in p["links"]:link(x)
    for k,c in (("tags","#"),("mentions","@")):
        if k not in d:p[k]=list(dict.fromkeys(re.findall(r"(?<!\w)"+c+r"([\w.-]{1,100})",p["text"])))[:32]
    return p

class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pieces=[]
    def handle_data(self,s):self.pieces.append(s)
    def handle_starttag(self,tag,attrs):
        if tag in ("br","p","div"):self.pieces.append("\n")
def plain(s):
    h=Plain()
    h.feed(value(s.replace("\r",""),64000))
    h.close()
    return "".join(h.pieces).strip()

def alias(prefix,k):
    return prefix+sha256(k.encode()).hexdigest()[:28] if k else ""

def counts(d,map_):return {new:d[k] for k,new in map_.items() if k in d}

def chan(data,board):
    check(re.fullmatch("[a-z0-9]{1,12}",board))
    rows=data["posts"]
    check(type(rows) is list and 0<len(rows)<=5000)
    thread=rows[0]["no"]
    check(type(thread) is int and rows[0]["resto"]==0)
    for i,x in enumerate(rows):
        n=x["no"]
        check(type(n) is int and 0<n<10**16 and (not i or x["resto"]==thread))
        body=plain(x.get("com",""))
        if x.get("sub"):body=(plain(x["sub"])+"\n"+body).strip()
        refs=list(dict.fromkeys("4chan:"+board+":"+num for num in re.findall(r"(?<!>)>>([0-9]{1,16})\b",body)))
        refs.extend("4chan:"+b+":"+num for b,num in re.findall(r">>>/([a-z0-9]{1,12})/([0-9]{1,16})\b",body))
        yield dict(platform="4chan",key=f"4chan:{board}:{n}",post_id=f"{board}:{n}",thread=f"{board}:{thread}",
                   at=epoch(x["time"]),text=body,refs=refs,locator=f"posts[{i}] no. {n}",
                   url=f"https://boards.4chan.org/{board}/thread/{thread}#p{n}",
                   metrics=counts(x,{"replies":"replies"}))

def mastodon(data,number):
    check(re.fullmatch("[1-9][0-9]{0,23}",number) and type(data) is list and 0<len(data)<=5000)
    for i,x in enumerate(data):
        check(x.get("visibility","public")=="public")
        if i:check(stamp(x["created_at"])>=stamp(data[i-1]["created_at"]))
        yield dict(key=f"masto:{number}:{i}",post_id=number,platform="mastodon",at=x["created_at"],
              edited=x["created_at"] if i else "",edit_of=f"masto:{number}:{i-1}" if i else "",
              author=x.get("account",{}).get("acct",""),text=plain(x["content"]),
              url="https://mastodon.social/web/statuses/"+number,locator=f"history[{i}]")

def bsky(data):
    pending=[(data["thread"],"thread")]
    seen=set()
    while pending:
        node,loc=pending.pop()
        if "post" not in node:continue
        x=node["post"]
        uri=x["uri"]
        if uri in seen:continue
        seen.add(uri)
        check(len(seen)<=5000 and uri.startswith("at://") and "/app.bsky.feed.post/" in uri)
        r=x["record"]; reply=r.get("reply",{})
        handle=x["author"]["handle"]
        quote=r.get("embed",{}).get("record",{})
        quote=quote.get("record",quote).get("uri","")
        links=extract_links(r["text"])
        for facet in r.get("facets",[]):
            for f in facet.get("features",[]):
                if f.get("uri") and f["uri"] not in links:
                    try:links.append(link(f["uri"]))
                    except ValueError:pass
        yield dict(platform="bluesky",key=alias("bsky:",uri),post_id=uri,author=handle,at=r["createdAt"],
           reply_to=alias("bsky:",reply.get("parent",{}).get("uri","")),thread=reply.get("root",{}).get("uri",uri),
           text=r["text"],links=links,quote_of=alias("bsky:",quote),locator=loc,
           url="https://bsky.app/profile/"+handle+"/post/"+uri.rsplit("/",1)[1],
           language=",".join(r.get("langs",[])),metrics=counts(x,{"replyCount":"replies","likeCount":"likes","quoteCount":"quotes","repostCount":"reposts"}))
        if node.get("parent"):pending.append((node["parent"],loc+".parent"))
        pending.extend((item,loc+f".replies[{i}]") for i,item in enumerate(node.get("replies",[])))

def xtwitter(data):
    rows=data["data"]
    for i,x in enumerate(rows if isinstance(rows,list) else [rows]):
        check(x.get("protected",False) is False)
        n=x["id"]; check(re.fullmatch("[0-9]{1,24}",n))
        hist=x.get("edit_history_tweet_ids",[])
        j=hist.index(n) if n in hist else 0
        refs={v["type"]:"x:"+v["id"] for v in x.get("referenced_tweets",[])}
        urls=[v["expanded_url"] for v in x.get("entities",{}).get("urls",[]) if v.get("expanded_url")]
        urls.extend(extract_links(x["text"]))
        yield dict(links=list(dict.fromkeys(urls)),platform="x",key="x:"+n,post_id=n,at=x["created_at"],author=x.get("author_id",""),
            thread=x.get("conversation_id",""),text=x.get("note_tweet",{}).get("text",x["text"]),
            url="https://x.com/i/status/"+n,language=x.get("lang",""),client=x.get("source",""),locator=f"data[{i}]",
            reply_to=refs.get("replied_to",""),quote_of=refs.get("quoted",""),repost_of=refs.get("retweeted",""),
            edit_of="x:"+hist[j-1] if j else "",metrics=counts(x.get("public_metrics",{}),
            {"like_count":"likes","reply_count":"replies","quote_count":"quotes","retweet_count":"reposts","impression_count":"views","bookmark_count":"bookmarks"}))

def reddit(data):
    nodes=[(node,str(i)) for i,node in enumerate(data if isinstance(data,list) else [data])]
    total=0
    while nodes:
        node,loc=nodes.pop()
        row=node["data"]
        if node["kind"]=="Listing":
            nodes.extend((child,loc+f".{j}") for j,child in enumerate(row["children"]))
            continue
        if node["kind"]=="more":continue
        check(node["kind"] in ("t1","t3"))
        total+=1; check(total<=5000)
        n=row["name"]; parent=row.get("parent_id","")
        check(row.get("subreddit_type","public")=="public" and row["permalink"].startswith("/"))
        yield dict(platform="reddit",key="reddit:"+n,post_id=n,author=row.get("author") or "",
            thread=row.get("link_id",n),at=epoch(row["created_utc"]),url="https://www.reddit.com"+row["permalink"],
            text=(row.get("title","")+"\n"+row.get("body",row.get("selftext",""))).strip(),
            edited=epoch(row["edited"]) if row.get("edited") else "",reply_to="reddit:"+parent if parent else "",
            locator="listing "+loc,metrics=counts(row,{"score":"score","num_comments":"replies"}))
        if row.get("replies"):nodes.append((row["replies"],loc+".r"))

def youtube(data):
    for i,item in enumerate(data["items"]):
        s=item["snippet"]
        if "topLevelComment" in s:
            check(s.get("isPublic") is True)
            comments=[s["topLevelComment"]]+item.get("replies",{}).get("comments",[])
        else: comments=[item]
        for j,x in enumerate(comments):
            r=x["snippet"]; n=x["id"]; parent=r.get("parentId",""); video=r.get("videoId",s.get("videoId",""))
            yield dict(platform="youtube",key="yt:"+n,post_id=n,thread=parent or n,at=r["publishedAt"],
               edited=r.get("updatedAt","") if r.get("updatedAt")!=r["publishedAt"] else "",
               reply_to="yt:"+parent if parent else "",author=r.get("authorChannelId",{}).get("value",""),
               url="https://www.youtube.com/watch?v="+video+"&lc="+n,locator=f"items[{i}] comment {j}",
               text=r["textOriginal"] if "textOriginal" in r else plain(r["textDisplay"]),metrics=counts(r,{"likeCount":"likes"}))

def csv_rows(raw):
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    check(reader.fieldnames and len(set(reader.fieldnames))==len(reader.fieldnames) and set(reader.fieldnames)<=FIELDS)
    for row in reader:
        check(None not in row and None not in row.values())
        yield {k:(decode(v) if k in ("refs","media","tags","mentions","links","metrics") else v) for k,v in row.items() if v}

def convert(raw,fmt,scope="",captured="",prefix=""):
    check(len(raw)<=8_000_000 and (not prefix or re.fullmatch("[a-zA-Z0-9_-]{1,32}",prefix)))
    data=decode(raw) if fmt!="csv" else None
    if fmt=="csv":rows=csv_rows(raw)
    elif fmt=="json":
        check(data.get("schema")==SCHEMA and set(data)=={"schema","posts"} and type(data["posts"]) is list)
        rows=data["posts"]
    elif fmt=="4chan": rows=chan(data,scope)
    elif fmt=="bluesky": rows=bsky(data)
    elif fmt=="mastodon": rows=mastodon(data,scope)
    elif fmt=="x": rows=xtwitter(data)
    elif fmt=="reddit": rows=reddit(data)
    elif fmt=="youtube": rows=youtube(data)
    else:raise ValueError("Unknown social format")
    out=[]; seen=set()
    for i,d in enumerate(rows):
        check(i<5000)
        p=normalize(d,i)
        if captured:p["captured"]=stamp(captured)
        if prefix:
            for k in ("key","reply_to","quote_of","repost_of","edit_of"):
                if p[k]:p[k]=prefix+":"+p[k]
            p["refs"]=[prefix+":"+x for x in p["refs"]]
            p=normalize(p,i)
        check(p["key"] not in seen)
        seen.add(p["key"]);out.append(p)
    check(out)
    return out

def encode(rows):
    text=json.dumps({"schema":SCHEMA,"posts":rows},ensure_ascii=False,allow_nan=False,separators=(",",":"))
    check(len(text.encode())<=8000000)
    return text

def extract(case):
    out=[]; seen=set()
    for s in case["sources"]:
        if s.get("kind")!="public social records":continue
        for p in convert(s["text"].encode(),"json"):
            check(p["key"] not in seen and len(out)<5000)
            seen.add(p["key"])
            out.append(dict(p,source_id=s["id"]))
    return sorted(out,key=lambda p:(p["at"],p["key"]))

def scope_from_url(sid,url):
    u=urlsplit(url)
    check(u.scheme=="https" and u.netloc=={"R122":"a.4cdn.org","R123":"mastodon.social","R124":"public.api.bsky.app"}[sid] and not u.fragment)
    if sid=="R122":
        m=re.fullmatch(r"/([a-z0-9]{1,12})/thread/([1-9][0-9]{0,15})\.json",u.path)
        check(m and not u.query)
        return m[1],m[2]
    if sid=="R123":
        m=re.fullmatch(r"/api/v1/statuses/([1-9][0-9]{0,23})/history",u.path)
        check(m and not u.query)
        return m[1],""
    check(sid=="R124" and u.path=="/xrpc/app.bsky.feed.getPostThread")
    params=parse_qs(u.query,keep_blank_values=True,strict_parsing=True)
    check(set(params)=={"uri","depth","parentHeight"} and params["depth"]==["2"] and params["parentHeight"]==["2"]
          and len(params["uri"])==1 and re.fullmatch(r"at://did:plc:[a-z2-7]{24}/app\.bsky\.feed\.post/[a-z0-9]{13}",params["uri"][0]))
    return "",params["uri"][0]

def packet_rows(sid,url,raw,captured,prefix=""):
    scope,expected=scope_from_url(sid,url)
    rows=convert(raw,KINDS[sid],scope,captured,prefix)
    if expected:check(rows[0]["post_id"]==(scope+":"+expected if scope else expected))
    return rows
