"""Fixed public forum and social GET routes. No account, cookies, links or media fetch."""
import json
import re
from urllib.parse import parse_qs, urlsplit

_HN = "https://hn.algolia.com/api/v1/"
_FIREBASE = "https://hacker-news.firebaseio.com/v0/item/"
_BSKY = "https://public.api.bsky.app/xrpc/app.bsky.feed."
_POST = r"at://did:plc:[a-z2-7]{24}/app\.bsky\.feed\.post/[a-z2-7]{13}"
_EXAMPLE = "at://did:plc:" + "a"*24 + "/app.bsky.feed.post/3aaaaaaaaaaaa"
_PAGED = {"R130","R130-comments"}
_OPERATIONS = {
    "R130": ("hn_stories", "Search Hacker News stories by date via Algolia.", "query"),
    "R130-comments": ("hn_comments", "Search Hacker News comments by date via Algolia.", "query"),
    "R130-item": ("hn_item", "Fetch one Hacker News item and child IDs via Firebase.", "item_id"),
    "R130-thread": ("hn_thread", "Fetch an indexed Hacker News discussion tree via Algolia. Replies may be missing.", "item_id"),
    "R131": ("bluesky_search", "Search recent public Bluesky posts. Access may be denied. First page only.", "query"),
    "R131-post": ("bluesky_post", "Fetch one public Bluesky post by its AT URI.", "post_uri"),
    "R131-quotes": ("bluesky_quotes", "Fetch the first public page quoting a Bluesky post by AT URI.", "post_uri"),
}
_FIELDS = {
    "query":{"type":"string","minLength":1,"maxLength":160},
    "item_id":{"type":"integer","minimum":1,"maximum":99999999999},
    "post_uri":{"type":"string","minLength":1,"maxLength":128,
                "description":"AT URI with a did:plc repository, app.bsky.feed.post collection and 13-character post key."}
}
def definitions(tool):
    out=[]
    for sid,(name,description,field) in _OPERATIONS.items():
        params={field:dict(_FIELDS[field])}
        if sid in _PAGED:params["page"]={"type":"integer","minimum":1,"maximum":50,"default":1}
        out.append(tool("collect_"+name,description+" Public staging with operator approval.",(field,),**params))
    return out

def inputs(name,args):
    for sid,(key,_,field) in _OPERATIONS.items():
        if name=="blume_collect_"+key:
            return [{"resource":sid,"term":str(args[field]),"page":args.get("page",1)}]
    raise ValueError("Unknown public social operation")

def routes(c):
    def builder(sid):
        def build(term,page):
            if sid in _PAGED:
                tag="story" if sid=="R130" else "comment"
                return c.get(_HN+"search_by_date",{"query":c.qtext(term),"tags":tag,
                                                      "hitsPerPage":20,"page":page-1})
            c.need(page==1,"Single record or first page only")
            if sid.startswith("R130"):
                number=c.identifier(term,r"[1-9][0-9]{0,10}")
                return c.get(_FIREBASE+number+".json" if sid=="R130-item" else _HN+"items/"+number)
            if sid=="R131":
                return c.get(_BSKY+"searchPosts",{"q":c.qtext(term),"sort":"latest","limit":20})
            uri=c.identifier(term,_POST)
            if sid=="R131-quotes":return c.get(_BSKY+"getQuotes",{"uri":uri,"limit":20})
            return c.get(_BSKY+"getPosts",{"uris":uri})
        return build
    result={}
    for sid,(name,desc,field) in _OPERATIONS.items():
        example={"query":"example","item_id":"1","post_uri":_EXAMPLE}[field]
        docs=("https://github.com/HackerNews/API" if sid=="R130-item" else
              "https://hn.algolia.com/api" if sid.startswith("R130") else "https://endpoints.bsky.app/")
        result[sid]=c.route(name.replace("_"," "),desc,example,docs,builder(sid))
    return result

def validate(spec,raw):
    """Reject unusable responses. Empty, well-formed result pages are valid observations."""
    sid=spec["adapter"]
    if sid not in _OPERATIONS:return
    def check(ok):
        if not ok:raise ValueError("Unexpected social response or record ID")
    url=urlsplit(spec["url"])
    data=json.loads(raw)
    check(isinstance(data,dict))
    if sid in _PAGED:
        rows=data.get("hits")
        check(isinstance(rows,list) and len(rows)<=20 and data.get("page")==spec["page"]-1)
        for row in rows:
            check(isinstance(row,dict) and re.fullmatch(r"[1-9][0-9]{0,10}",str(row.get("objectID"))))
    elif sid.startswith("R130"):
        check(str(data.get("id"))==url.path.rsplit("/",1)[-1].removesuffix(".json"))
        check(not (data.get("deleted") or data.get("dead")) and data.get("type") in
              ("comment","story","job","poll","pollopt"))
        if sid=="R130-thread":check(isinstance(data.get("children"),list))
    else:
        rows=data.get("posts")
        check(isinstance(rows,list) and len(rows)<=(1 if sid=="R131-post" else 20))
        query=parse_qs(url.query)
        if sid=="R131-quotes":check(data.get("uri")==query["uri"][0])
        for row in rows:
            check(isinstance(row,dict) and isinstance(row.get("record"),dict)
                  and isinstance(row.get("uri"),str) and row["uri"].startswith("at://"))
            if sid=="R131-post":check(row["uri"]==query["uris"][0])

def validate_packet(packet,raw):
    """Recheck adapter, query shape and record IDs on the offline side. No HTTP client."""
    sid=packet["adapter"]
    url=packet["requested_url"]
    parsed=urlsplit(url)
    params=parse_qs(parsed.query,keep_blank_values=True,strict_parsing=True,max_num_fields=5)
    def check(ok):
        if not ok: raise ValueError("Unexpected social packet route")
    def parameter(key):
        vals=params.get(key,[])
        check(len(vals)==1 and 0<len(vals[0])<=160 and vals[0].isprintable() and vals[0].strip())
        return vals[0]
    page=1
    base=url.split("?")[0]
    if sid in _PAGED:
        check(base==_HN+"search_by_date" and set(params)=={"query","page","hitsPerPage","tags"})
        parameter("query")
        check(parameter("tags")==("story" if sid=="R130" else "comment") and parameter("hitsPerPage")=="20")
        page=int(parameter("page"))+1
        check(1<=page<=50)
    elif sid in ("R130-item","R130-thread"):
        start,end=(_FIREBASE,".json") if sid=="R130-item" else (_HN+"items/","")
        check(re.fullmatch(re.escape(start)+r"[1-9][0-9]{0,10}"+re.escape(end),url))
    elif sid=="R131":
        check(base==_BSKY+"searchPosts" and set(params)=={"q","sort","limit"})
        check(parameter("q") and parameter("limit")=="20" and parameter("sort")=="latest")
    elif sid=="R131-post":
        check(base==_BSKY+"getPosts" and set(params)=={"uris"} and re.fullmatch(_POST,parameter("uris")))
    else:
        check(sid=="R131-quotes" and base==_BSKY+"getQuotes" and set(params)=={"uri","limit"})
        check(re.fullmatch(_POST,parameter("uri")) and parameter("limit")=="20")
    validate(dict(adapter=sid,url=url,page=page),raw)
