"""Public staging recipes. Callers never supply paths, headers, request bodies or credentials."""
from pathlib import Path
from urllib.parse import urlsplit
from blume_mcp import _tool, _valid, QUERY
import collection_jobs as jobs
import social_routes

RESOURCE={"type":"string","minLength":4,"maxLength":32}
TERM={"type":"string","minLength":1,"maxLength":1500}
def integer(lo,hi,default=1):
    return {"type":"integer","minimum":lo,"maximum":hi,"default":default}
ENTRY=_tool("entry","",("resource","term"),resource=RESOURCE,term=TERM,
            mode={"type":"string","enum":["api","document"]},page=integer(1,50),pages=integer(1,5))["inputSchema"]
BATCH={"items":{"type":"array","minItems":1,"maxItems":jobs.CAP,"items":ENTRY},
       "rounds":integer(1,jobs.MAX_ROUNDS),"interval_minutes":integer(15,1440,15)}
RECIPES={
    "bill_editions":("US bill metadata plus available text editions.",("bill",),
                     lambda a:[("R001",a["bill"]),("R001-text",a["bill"])]),
    "official_publication":("GovInfo package record and exact publication PDF.",("package_id",),
                       lambda a:[("R002",a["package_id"]),("R002-pdf",a["package_id"])]),
    "rulemaking":("Federal Register notices and Regulations.gov documents.",("query",),
                       lambda a:[("R008",a["query"]),("R120",a["query"])]),
    "issuer":("SEC issuer filing history plus XBRL financial facts.",("cik",),
                       lambda a:[("R021",a["cik"]),("R021-facts",a["cik"])]),
    "public_contracts":("Lobbying filings, LEI candidates and federal awards for one organization.",("organization","start","end"),
                       lambda a:[("R014",a["organization"]),("R024",a["organization"]),
                                 ("R020",":".join(a[k] for k in ("organization","start","end")))]),
    "election_spending":("Fetch separate FEC employer totals and independent expenditure reports. Verify the committee relationship separately.",
                       ("committee","cycle","candidate"),lambda a:[("R012",a["committee"]+":"+a["cycle"]),("R013",a["candidate"])]),
    "literature":("Crossref bibliographic records, arXiv preprints and PubMed citations.",("query",),
                       lambda a:[(k,a["query"]) for k in ("R071","R075","R073")]),
    "archive_indexes":("Wayback availability and one Common Crawl index for an exact public URL. No archiving request.",
                       ("url","index"),lambda a:[("R083",a["url"]),("R106",a["index"]+" "+a["url"])]),
    "public_discussion":("Public keyword search across Hacker News stories, comments and Bluesky. Coverage varies.",
                       ("query",),lambda a:[(k,a["query"]) for k in ("R130","R130-comments","R131")]),
    "post_context":("Public Bluesky post and first page of quotes for one AT URI.",
                       ("post_uri",),lambda a:[(k,a["post_uri"]) for k in ("R131-post","R131-quotes")]),
}
FIELDS={"url":TERM,"bill":dict(QUERY,description="Congress:type:number, e.g. 119:hr:1"),
        "index":dict(QUERY,description="CC-MAIN-YYYY-NN"),"start":dict(QUERY,description="YYYY-MM-DD"),
        "end":dict(QUERY,description="YYYY-MM-DD"),"post_uri":dict(QUERY,description="Public post AT URI")}
PREVIEW=_tool("collection_preview","Validate, deduplicate and count a proposed public plan without connecting or saving.",("items",),**BATCH)
RUN=_tool("collect_batch","Run an approved public plan locally. Up to 24 unique requests per round and 60 total. Receipts only.",("items",),**BATCH)
RECHECK=_tool("collection_recheck","Operator selects a previous run locally. Verify its receipts and reapprove its exact requests for comparison.")
TOOLS=[PREVIEW,RUN,RECHECK]+social_routes.definitions(_tool)
for name,(desc,fields,_) in RECIPES.items():
    TOOLS.append(_tool("collect_"+name,desc+" Review before collection.",fields,**{k:FIELDS.get(k,QUERY) for k in fields}))
for t in TOOLS[1:]:
    t["annotations"].update(readOnlyHint=False,idempotentHint=False,openWorldHint=True)
NAMES={t["name"] for t in TOOLS}


def valid(schema,args):
    if "items" not in schema["properties"]:return _valid(schema,args)
    if type(args) is not dict or type(args.get("items")) is not list:return False
    items=args["items"]
    plain={"required":[],"properties":{k:v for k,v in BATCH.items() if k!="items"}}
    return (1<=len(items)<=jobs.CAP and _valid(plain,{k:v for k,v in args.items() if k!="items"})
            and all(_valid(ENTRY,x) for x in items))


def make_plan(name,args):
    if name in (RUN["name"],PREVIEW["name"]):
        return jobs.prepare(**args)
    key=name.removeprefix("blume_collect_")
    if key in RECIPES:
        return jobs.prepare([dict(resource=k,term=v) for k,v in RECIPES[key][2](args)])
    return jobs.prepare(social_routes.inputs(name,args))


def confirm(root,text):
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText
    ok=False
    win=tk.Toplevel(root)
    win.title("Blume   |   Review public requests")
    tk.Label(win,text="Approve only public terms, authorized access and zero incremental cost.\nPublishers can log requests. No case data. No automatic provider fallback.",pady=10).pack()
    field=ScrolledText(win,wrap="char",width=84,height=18)
    field.insert("1.0",text)
    field.configure(state="disabled")
    field.pack(fill="both",expand=True)
    def accept():
        nonlocal ok
        ok=True
        win.destroy()
    tk.Button(win,text="Cancel",command=win.destroy).pack(side="left",padx=15,pady=10)
    tk.Button(win,text="Collect this plan",command=accept).pack(side="right",padx=15,pady=10)
    win.bind("<Escape>",lambda _:win.destroy())
    win.grab_set()
    root.wait_window(win)
    return ok


def run(name,args):
    repeat=name==RECHECK["name"]
    plan=None if repeat else make_plan(name,args)
    if name==PREVIEW["name"]:
        return {"plan_id":jobs.digest(plan),"per_round":len(plan["requests"]),
                "max_requests":len(plan["requests"])*plan["rounds"],"byte_budget":jobs.MAX_TOTAL,
                "requests":[{"adapter":s["adapter"],"host":urlsplit(s["url"]).hostname,
                             "page":s["page"],"local_access_setting":bool(s.get("auth")),
                             "policy_check":bool(s.get("direct"))} for s in plan["requests"]]}
    import tkinter as tk
    from tkinter import filedialog
    root=tk.Tk()
    root.withdraw()
    try:
        previous=None
        if repeat:
            old=filedialog.askdirectory(title="Select a prior public Blume run",mustexist=True,parent=root)
            if not old:return {"status":"cancelled"}
            previous=Path(old)
            plan=jobs.replay(previous)
        folder=filedialog.askdirectory(title="Separate public staging folder for a new run",mustexist=True,parent=root)
        if not folder:return {"status":"cancelled"}
        return jobs.execute(plan,Path(folder),lambda text:confirm(root,text),previous)
    finally:root.destroy()
