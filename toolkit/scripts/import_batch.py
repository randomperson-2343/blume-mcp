"""Import only verified public run receipts, atomically, on the offline operator machine."""
import json
import hashlib
from pathlib import Path
import re
from engine import require
import evidence_packet as ep
from privacy import guard

def batch_patch(case,folder,uid,confirm,report):
    guard()
    require(folder.is_dir() and not folder.is_symlink(),"Select a local public run directory")
    receipts=[]
    for path in folder.iterdir():
        if re.fullmatch(r"[0-9]{6}\.receipt",path.name):
            require(len(receipts)<60,"Split oversized runs")
            receipts.append(path)
    require(receipts,"No run receipts")
    if not confirm("Verify the batch and prepare an offline import of authorized public records only?"):return
    seen={s.get("capture","") for s in case["sources"]}
    names={}
    rows=[]
    total=0
    gaps=duplicates=0
    for path in sorted(receipts):
        guard()
        require(path.is_file() and not path.is_symlink(),"Invalid receipt file")
        with path.open("rb") as f:raw=f.read(4097)
        require(len(raw)<=4096,"Invalid receipt size")
        r=json.loads(raw,object_pairs_hook=ep._unique)
        status=r["status"]
        if status in ("skipped","failed"):
            gaps+=1
            continue
        name=r["packet"]
        require(status in ("new","unchanged","changed") and re.fullmatch(r"[0-9]{6}\.blumeevidence",name),"Invalid receipt")
        pair=(r["adapter"],r["file_sha256"],r["request_id"])
        if name in names:
            require(names[name]==pair,"Conflicting receipt")
            duplicates+=1
            continue
        names[name]=pair
        packet=folder/name
        total+=packet.stat().st_size if not packet.is_symlink() else 0
        require(total<=180_000_000,"Split oversized runs")
        p,_=ep.read_packet(packet)
        request=[p["adapter"],p["method"],p["requested_url"],p["request_body"]]
        request_id=hashlib.sha256(json.dumps(request,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        require(pair==(p["adapter"],p["file_sha256"],request_id),"Receipt does not match packet")
        title=f"{p['publisher']} · {p['adapter']} · {p['retrieved_utc']} · {path.stem}"
        # Keep unknown dates blank. Use a conservative shared origin until a human resolves lineage.
        src=ep.as_source(packet,uid(),title,"Unresolved public collection",confirm_ocr=confirm)
        require(src["file_sha256"]==p["file_sha256"] and src["url"]==p["requested_url"],"Packet changed")
        if src["capture"] in seen:
            duplicates+=1
            continue
        seen.add(src["capture"])
        rows.append(src)
        require(sum(len(s["text"]) for s in rows)<32_000_000,"Use individual packet imports")
    if any(s["kind"]=="public social records" for s in rows):
        from social_import import extract
        extract({"sources":case["sources"]+rows})
    guard()
    report({"new_sources":[s["title"] for s in rows],"failed_or_skipped":gaps,"repeated":duplicates})
    if not rows or not confirm("Import these sources together? Publication dates and original source families still need review."):return
    guard()
    return {"revision":case["revision"],"sources":rows,"action":"Imported public batch after packet verification"}
