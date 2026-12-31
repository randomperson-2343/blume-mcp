"""Offline import of one manually transferred public evidence packet. No networking."""
from __future__ import annotations
import base64
import hashlib
import io
import json
import re
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
import cia_readingroom as cia
from engine import require
from privacy import guard

MAX_PACKET=22_000_000
MAX_RAW=16_000_000
NO_TEXT="[No selectable text; inspect original offline]"
FIELDS={"schema","resource_id","adapter","publisher","requested_url","method","request_body","retrieved_utc",
        "http_status","media_type","response_headers","byte_length","file_sha256","payload_base64"}
def _unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"Duplicate packet field");out[k]=v
    return out
def _clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]"," ",text).replace("\f"," ").strip()

def load_bytes(data):
    require(0<len(data)<=MAX_PACKET,"Invalid capture packet size")
    p=json.loads(data.decode("utf-8"),object_pairs_hook=_unique)
    require(type(p) is dict and set(p)==FIELDS and p["schema"]=="blume.public-evidence.v1","Invalid capture packet schema")
    require(type(p["byte_length"]) is int and 0<p["byte_length"]<=MAX_RAW,"Invalid evidence size")
    require(p["http_status"]==200 and p["method"] in ("GET","POST") and p["media_type"] in ("pdf","json","ndjson","xml","text","csv"),"Invalid capture type")
    require(re.fullmatch(r"R\d{3}",p["resource_id"]) and re.fullmatch(r"R\d{3}(?:-[a-z]+)?",p["adapter"]),"Invalid catalog or adapter ID")
    routes=json.loads((Path(__file__).resolve().parent.parent/"assets"/"collection-provenance.json").read_text(encoding="utf-8"))
    r=routes.get(p["adapter"])
    require(r and p["resource_id"]==p["adapter"].split("-")[0] and r["publisher"]==p["publisher"] and p["method"] in r["methods"],"Capture publisher, resource or adapter mismatch")
    require(isinstance(p["requested_url"],str) and len(p["requested_url"])<=1500 and p["requested_url"].isprintable(),"Invalid capture URL")
    u=urlsplit(p["requested_url"])
    require(u.scheme=="https" and u.hostname in r["hosts"] and u.netloc.lower()==u.hostname.lower() and not u.fragment,"Invalid capture URL or source hostname")
    def secret_key(k):
        return str(k).lower().replace("-","_") in {"api_key","apikey","api_token","token","wskey","key","appname","access_token","password","secret","authorization","credential","signature","sig"}
    require(not any(secret_key(k) for k,v in parse_qsl(u.query,keep_blank_values=True)),"Credential-like URL field")
    if p["method"]=="GET":require(p["request_body"] is None,"GET capture cannot contain request body")
    else:
        require(u.hostname=="api.usaspending.gov" and u.path=="/api/v2/search/spending_by_award/" and isinstance(p["request_body"],dict),"Invalid read-only POST capture")
        body=p["request_body"]
        require(set(body)=={"filters","fields","page","limit","sort","order","subawards"} and isinstance(body["filters"],dict) and set(body["filters"])=={"recipient_search_text","time_period","award_type_codes"},"Unexpected collection query body")
        def safe(x):
            if isinstance(x,dict):return all(not secret_key(k) and safe(v) for k,v in x.items())
            if isinstance(x,list):return all(safe(v) for v in x)
            return x is None or type(x) in (str,bool,int,float)
        require(safe(body),"Credential-like request body")
    when=datetime.fromisoformat(p["retrieved_utc"])
    require(when.tzinfo is not None,"Capture time must include timezone")
    require(type(p["response_headers"]) is dict and set(p["response_headers"])=={"Content-Type","ETag","Last-Modified","Date"}
            and all(isinstance(v,str) and len(v)<=2048 and (not v or v.isprintable()) for v in p["response_headers"].values()),"Invalid captured headers")
    raw=base64.b64decode(p["payload_base64"],validate=True)
    require(len(raw)==p["byte_length"] and hashlib.sha256(raw).hexdigest()==p["file_sha256"],"Capture hash or byte length mismatch")
    if p["resource_id"]=="R121":
        require(cia.pdf_url(p["requested_url"])==p["requested_url"] and p["media_type"]=="pdf"
                and cia.valid_pdf(raw),"Expected a complete public CIA PDF")
    if p["resource_id"] in ("R122","R123","R124"):
        from social_import import packet_rows
        require(p["media_type"]=="json","Expected public discussion JSON")
        try:packet_rows(p["resource_id"],p["requested_url"],raw,p["retrieved_utc"])
        except Exception:raise ValueError("Invalid public discussion packet") from None
    if p["resource_id"] in ("R130","R131"):
        from social_routes import validate_packet
        require(p["media_type"]=="json","Expected discussion JSON")
        validate_packet(p,raw)
    return p,raw

def read_packet(path):
    guard()
    q=Path(path);require(q.is_file() and not q.is_symlink() and q.suffix==".blumeevidence","Choose a direct local capture packet")
    with q.open("rb") as f:data=f.read(MAX_PACKET+1)
    p,raw=load_bytes(data)
    guard()
    return p,raw

def normalized_text(raw,kind):
    if kind=="pdf":
        require(raw.startswith(b"%PDF-"),"Invalid PDF header")
        if find_spec("fitz"):
            import fitz
            with fitz.open(stream=raw,filetype="pdf") as pdf:
                require(not pdf.needs_pass and 0<len(pdf)<=700,"Use unlocked PDF with at most 700 pages")
                pages=[_clean(p.get_text() or "") or NO_TEXT for p in pdf]
        else:
            from pypdf import PdfReader
            pdf=PdfReader(io.BytesIO(raw))
            require(not pdf.is_encrypted and 0<len(pdf.pages)<=700,"Use unlocked PDF with at most 700 pages")
            pages=[_clean(p.extract_text() or "") or NO_TEXT for p in pdf.pages]
        # Preserve physical page locators. Always verify visual page against text layer.
        text="\f".join(pages)
    elif kind=="json":
        v=json.loads(raw)
        text=_clean(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False))
    elif kind=="ndjson":
        text="\f".join(_clean(json.dumps(json.loads(s),ensure_ascii=False,indent=2,allow_nan=False)) for s in raw.splitlines() if s.strip())
    else:text=_clean(raw.decode("utf-8-sig"))
    require(0<len(text)<=8_000_000,"Extracted text exceeds vault source limit; preserve original packet and use a smaller record")
    return text

def _scan_text(raw,text,confirm_ocr):
    pages=text.split("\f")
    scans=[i for i,page in enumerate(pages) if page==NO_TEXT]
    if not scans or len(pages)>40 or not find_spec("fitz"):
        return text,[]
    from forensics import capabilities,ocr_pdf_page
    caps=capabilities()
    if not (caps["tesseract"] or caps["bundled Tesseract"]):
        return text,[]
    guard()
    if not confirm_ocr(f"Run offline English OCR on {len(scans)} PDF page(s) without selectable text? Check results against the original."):
        return text,[]
    import fitz
    with fitz.open(stream=raw,filetype="pdf") as doc:
        for i in scans:
            pages[i]=_clean(ocr_pdf_page(doc[i])) or "[No text recognized]"
    text="\f".join(pages)
    require(0<len(text)<=8_000_000,"OCR text exceeds source limit")
    return text,[i+1 for i in scans]

def as_source(path,sid,title,origin,when="",confirm_ocr=None):
    guard()
    p,raw=read_packet(path)
    from social_import import KINDS,packet_rows,encode
    social=p["resource_id"] in KINDS
    if p["resource_id"] in ("R130","R131"):
        from forum_import import packet_rows as forum_rows
        rows=forum_rows(p["resource_id"],p["requested_url"],raw,p["retrieved_utc"],sid[:32])
        social=bool(rows)
        text=encode(rows) if social else normalized_text(raw,"json")
    elif social:
        text=encode(packet_rows(p["resource_id"],p["requested_url"],raw,p["retrieved_utc"],sid[:32]))
    else:
        text=normalized_text(raw,p["media_type"])
    capture={k:v for k,v in p.items() if k!="payload_base64"}
    if p["media_type"]=="pdf" and confirm_ocr is not None:
        text,scans=_scan_text(raw,text,confirm_ocr)
        if scans:
            capture["local_ocr"]={"pages":scans,"language":"eng","engine":"Tesseract"}
    # Exact raw bytes remain in the separately protected packet. Store capture provenance in the encrypted source.
    meta=json.dumps(capture,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    require(len(meta)<=12000,"Capture metadata exceeds source limit")
    guard()
    return {"id":sid,"title":title,"publisher":p["publisher"],"origin":origin,"date":when,
            "url":p["requested_url"],"retrieved":datetime.fromisoformat(p["retrieved_utc"]).date().isoformat(),
            "file_sha256":p["file_sha256"],"kind":"public social records" if social else "collected public "+p["media_type"],"text":text,"capture":meta}
