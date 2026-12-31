"""Read-only local analytics registry. The caller only supplies validated in-memory snapshots."""
import json
import social_graph, social_metadata, social_content, drive_evidence

MODULES=((social_metadata,"social_"),(social_content,"social_"),(social_graph,"social_"),(drive_evidence,"drive_"))
REGISTRY={}
for module,prefix in MODULES:
    for name,spec in module.SPECS.items():
        full=prefix+name
        if full in REGISTRY: raise RuntimeError("Duplicate analysis tool")
        REGISTRY[full]=(module,name,spec)

def definitions(tool,id_,query,paging):
    fields={k:id_ for k in ("key","other","source_id","source_b","thread","claim_id","entity_id")}
    fields.update(platform={"type":"string","minLength":1,"maxLength":48},query=query,
                  hours={"type":"integer","minimum":1,"maximum":8760},
                  days={"type":"integer","minimum":0,"maximum":3660})
    out=[]
    for full,(_,_,(description,required,optional)) in REGISTRY.items():
        props={key:fields[key] for key in (required+" "+optional).split()}
        out.append(tool(full,description,required.split(),**props,**paging))
    return out

def run(full,args,case):
    if case is None or case.get("privacy")!="private":raise PermissionError
    module,suffix,_=REGISTRY[full]
    is_drive=module is drive_evidence
    if is_drive:
        posts=[]
        note="Read-only imported observations. Verify matches against authorized copies and original examination notes."
    else:
        from social_import import extract
        posts=extract(case)
        note="Imported public captures only. Similarity, timing and citations cannot establish identity, coordination or influence."
    rows=module.run(suffix,args,posts,case)
    start=args.get("offset",0)
    page=[]
    size=0
    for row in rows[start:start+args.get("limit",10)]:
        size+=len(json.dumps(row,ensure_ascii=False,allow_nan=False).encode())
        if size>30000:
            if not page:raise ValueError
            break
        page.append(row)
    end=start+len(page)
    result=dict(records=page,total=len(rows),next_offset=end if end<len(rows) else None,limitations=note)
    if not is_drive:result["captures_analyzed"]=len(posts)
    return result
