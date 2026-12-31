"""Independent public-collection MCP. GUI approval for each explicit plan; no private ledger access."""
import json
import os
import sys
sys.dont_write_bytecode=True
from collector import inventory_status, build, collect, save_packet
from blume_mcp import _fail,_content,_tool,_unique,_reject_constant,MODERN,LEGACY,NS,MAX_LINE,MAX_TEXT,LIMIT,OFFSET
from pathlib import Path
SERVER={"name":"blume-public-collection","version":"0.4.1"}
LIST=_tool("collection_list","List public collection routes and limitations; not a database query.",offset=OFFSET,limit=LIMIT)
COLLECT=_tool("public_collect","Request one public-record acquisition; human confirms exact provider query and selects a fresh local evidence packet. NO case data. No page contents returned.",
              ("resource","term"),resource={"type":"string","minLength":4,"maxLength":30},
              term={"type":"string","minLength":1,"maxLength":1500},
              page={"type":"integer","minimum":1,"maximum":50,"default":1},
              mode={"type":"string","enum":["api","document"]})
COLLECT["annotations"]={"readOnlyHint":False,"destructiveHint":False,"idempotentHint":False,"openWorldHint":True}
import job_tools
TOOLS=[LIST,COLLECT]+job_tools.TOOLS

def approved_collect(args):
    spec=build(args["resource"],args["term"],args.get("page",1),args.get("mode")=="document")
    import tkinter as tk
    from tkinter import messagebox,filedialog
    root=tk.Tk();root.withdraw()
    try:
        body=json.dumps(spec.get("body"),indent=2) if spec.get("body") else ""
        note=(f"Collect ONE public record?\n\n{spec['method']} {spec['url']}\n{body}\n\n"
              "This sends the visible public query to the publisher. No vault, hosted AI, private leads, login, paying or proxy. Confirm only if you started this local client, checked the source's terms and have zero incremental cost.")
        if not messagebox.askyesno("Blume public collection",note,default="no",parent=root):return {"status":"cancelled"}
        path=filedialog.asksaveasfilename(parent=root,title="New public evidence packet in separate staging",defaultextension=".blumeevidence",filetypes=[("Blume public evidence","*.blumeevidence")])
        if not path:return {"status":"cancelled"}
        p=Path(path)
        if p.exists() or p.is_symlink() or p.suffix!=".blumeevidence":return {"status":"declined"}
        packet=collect(spec,system_proxy=False)
        save_packet(packet,p)
        # The operator, not the model, controls the staging folder and sees raw evidence.
        return {"status":"saved","publisher":packet["publisher"],"resource_id":packet["resource_id"],
                "byte_length":packet["byte_length"],"file_sha256":packet["file_sha256"],
                "retrieved_utc":packet["retrieved_utc"],"message":"Transfer the selected packet manually to the independent offline case machine."}
    finally:root.destroy()

def reply(req,state):
    if not isinstance(req,dict) or req.get("jsonrpc")!="2.0" or not isinstance(req.get("method"),str):
        return _fail(None,-32600,"Invalid request")
    method=req["method"];params=req.get("params",{})
    if "id" not in req:
        if method=="notifications/initialized" and state.get("initialized"):state["ready"]=True
        return None
    i=req["id"]
    if type(i) not in (str,int) or not isinstance(params,dict) or not isinstance(params.get("_meta",{}),dict):
        return _fail(None,-32600,"Invalid request")
    meta=params.get("_meta",{});modern=NS+"protocolVersion" in meta
    if modern and (meta.get(NS+"protocolVersion")!=MODERN or not isinstance(meta.get(NS+"clientCapabilities"),dict)):
        return _fail(i,-32602,"Unsupported discovery metadata")
    info={"capabilities":{"tools":{}},"instructions":"Separate local public staging only. Never submit case details. Operator approves each bounded plan. No private records. For repeat runs keep this process open."}
    if method=="server/discover" and modern:result={**info,"supportedVersions":[MODERN]}
    elif method=="initialize" and not modern:
        wanted=params.get("protocolVersion")
        if not isinstance(wanted,str):return _fail(i,-32602,"Invalid version")
        state.update(initialized=True,ready=False);result={**info,"protocolVersion":wanted if wanted in LEGACY else LEGACY[0],"serverInfo":SERVER}
    elif method=="ping":result={}
    elif not modern and not state.get("ready"):return _fail(i,-32602,"Initialize first")
    elif method=="tools/list":
        if params.get("cursor") is not None:return _fail(i,-32602,"Invalid cursor")
        result={"tools":TOOLS}
    elif method=="tools/call":
        t=next((x for x in TOOLS if x["name"]==params.get("name")),None)
        a=params.get("arguments",{})
        if t is None or params.keys()-{"_meta","name","arguments"} or not job_tools.valid(t["inputSchema"],a):
            return _fail(i,-32602,"Invalid tool arguments")
        try:
            if t is LIST:
                rows=inventory_status();o=a.get("offset",0);n=a.get("limit",10)
                data={"records":rows[o:o+n],"total":len(rows),"next_offset":o+n if o+n<len(rows) else None}
            elif t is COLLECT:data=approved_collect(a)
            else:data=job_tools.run(t["name"],a)
            output=json.dumps(data,ensure_ascii=False,allow_nan=False)
            result=_content(output) if len(output.encode())<=MAX_TEXT else _content("Result too large",True)
        except Exception:result=_content("Collection unavailable, declined or failed. No automatic retry or fallback.",True)
    else:return _fail(i,-32601,"Method not found")
    if modern:result.update(resultType="complete",_meta={NS+"serverInfo":SERVER})
    return {"jsonrpc":"2.0","id":i,"result":result}

def main():
    # No first-use unlock dialog or credential entry. The human starts a dedicated local client.
    if len(sys.argv)!=1 or any(os.environ.get(k) for k in ("SSH_CLIENT","SSH_CONNECTION","CODESPACES","CODEX_CLOUD","GITHUB_ACTIONS","REMOTE_CONTAINERS","CLOUD_SHELL","COLAB_RELEASE_TAG","WSL_INTEROP")):
        return 2
    state={}
    while True:
        try:
            line=sys.stdin.buffer.readline(MAX_LINE+1)
            if not line:return 0
            if len(line)>MAX_LINE:return 2
            try:req=json.loads(line.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_reject_constant);out=reply(req,state)
            except (ValueError,RecursionError):out=_fail(None,-32700,"Parse error")
            if out is not None:
                sys.stdout.buffer.write(json.dumps(out,ensure_ascii=True,separators=(",",":")).encode()+b"\n");sys.stdout.buffer.flush()
        except (Exception,KeyboardInterrupt):return 2

if __name__=="__main__":sys.exit(main())
