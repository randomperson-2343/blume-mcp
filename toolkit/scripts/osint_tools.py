"""Read-only intelligence over one validated snapshot. No paths, network or subprocesses."""
from collections import defaultdict
from difflib import SequenceMatcher
import json
import math
import re
import unicodedata
from engine import active, audit, digest, registry, reviewed, valid_date, source_groups

def norm(v):
    return " ".join(unicodedata.normalize("NFKC", v).casefold().split())

def record(case, group, identifier):
    return next(r for r in case[group] if r["id"] == identifier)

def source(case, identifier):
    r = record(case, "sources", identifier)
    if digest(r["text"]) != r["sha256"]:
        raise ValueError("Source integrity failed")
    return r

def ref(r, page=None):
    out = {k:r[k] for k in ("id","title","date","origin","sha256")}
    if page is not None: out["locator"] = "p. " + str(page)
    return out

def page(r, n):
    pages = r["text"].split("\f")
    if not 1 <= n <= len(pages): raise ValueError("Page unavailable")
    return pages[n-1]

def paged(rows, args):
    offset, limit = args.get("offset",0), args.get("limit",10)
    return {"records":rows[offset:offset+limit],"total":len(rows),
            "next_offset":offset+limit if offset+limit<len(rows) else None}

def clipped(t, n=280):
    return t[:n] + ("…" if len(t)>n else "")

def descriptor(r):
    return {k:r[k] for k in r if k != "text"}

def manifest(r):
    if r.get("kind") != "local forensic observation" or not r.get("file_sha256"):
        raise ValueError("Use an operator-imported forensic observation")
    # The manifest occupies a single page. OCR output, if present, follows it.
    m = json.loads(r["text"].split("\f",1)[0])
    if (not isinstance(m,dict) or m.get("schema")!=1 or
          m.get("file_sha256")!=r["file_sha256"]):
        raise ValueError("Invalid manifest")
    return m

def compare_text(left,right,a):
    # Return one bounded window from each page. Never claim complete-document coverage.
    p,q = a.get("page_a",1),a.get("page_b",1)
    start = a.get("char_offset",0)
    lraw,rraw = page(left,p),page(right,q)
    l,r=lraw[start:start+4000],rraw[start:start+4000]
    if start>max(len(lraw),len(rraw)): raise ValueError("Offset unavailable")
    lt,rt=re.findall(r"\w+|[^\w\s]",l),re.findall(r"\w+|[^\w\s]",r)
    m=SequenceMatcher(None,lt,rt,autojunk=True)
    rows=[{"operation":op,"a_tokens":[i,j],"b_tokens":[k,z],
           "a":clipped(" ".join(lt[i:j])),"b":clipped(" ".join(rt[k:z]))}
          for op,i,j,k,z in m.get_opcodes() if op!="equal"]
    return {"a":ref(left,p),"b":ref(right,q),"char_offset":start,
            "window_chars":4000,"more_characters":start+4000<max(len(lraw),len(rraw)),
            "token_similarity":round(m.ratio(),4),"changes":paged(rows,a),
            "limitations":"Token comparison within the selected windows; whitespace omitted. Insertions can shift later windows. Review full original pages."}

MASK=re.compile(r"\[\s*(?:redacted|withheld|deleted)\s*\]|(?:█|■|▓){2,}",re.I)
def masks(r,n):
    t=page(r,n)
    return [{"character_offset":m.start(),"marker":clipped(m.group(),80)} for m in MASK.finditer(t)]

def redaction_observations(r,n,a):
    if r.get("kind")!="local forensic observation":
        return {"text_markers":paged(masks(r,n),a),"vector_candidates":None,"text_page":n}
    m=manifest(r)
    if m.get("media_type")!="pdf": raise ValueError("Select a PDF observation or document text")
    if not 1<=n<=m["metadata"]["pages"]: raise ValueError("Page unavailable")
    candidate=next((v for v in m.get("vector_mask_candidates",[]) if v["page"]==n),None)
    return {"text_markers":paged(masks(r,n+1),a) if m.get("ocr_status")=="completed" else None,
            "vector_candidates":candidate,"text_page":n+1 if m.get("ocr_status")=="completed" else None}

def money_rows(case,args,donations=False):
    rows=active(case["transactions"])
    who=args.get("entity_id")
    if who:
        record(case,"entities",who)
        rows=[r for r in rows if who in (r["payer"],r["payee"])]
    if "payer" in args: rows=[r for r in rows if r["payer"]==args["payer"]]
    if "payee" in args: rows=[r for r in rows if r["payee"]==args["payee"]]
    if donations: rows=[r for r in rows if r["kind"] in ("employee","pac","corporate")]
    if "kind" in args: rows=[r for r in rows if r["kind"]==args["kind"]]
    if "from_date" in args: valid_date(args["from_date"]); rows=[r for r in rows if r["date"]>=args["from_date"]]
    if "to_date" in args: valid_date(args["to_date"]); rows=[r for r in rows if r["date"]<=args["to_date"]]
    if args.get("from_date","")>args.get("to_date","9999-12-31"): raise ValueError("Date order")
    rows=sorted(rows,key=lambda r:(r["date"],r["id"]))
    groups=defaultdict(int)
    for r in rows: groups[r["kind"]]+=r["cents"]
    return {"currency":"USD","by_kind_cents":dict(groups),"net_cents":sum(groups.values()),
            "refund_cents":sum(-r["cents"] for r in rows if r["cents"]<0),
            "transactions":paged(rows,args),
            "limitations":"Active ledger only, not a complete registry. Categories are operator-assigned; a payment does not establish influence. Employee receipts are not company payments."}

def edge_rows(c, who=None, ownership=False):
    if who: record(c,"entities",who)
    rows=[r for r in c["links"] if who is None or who in (r["from"],r["to"])]
    if ownership:
        rows=[r for r in rows if re.search(r"\b(owns?|owned|ownership|subsidiar(?:y|ies)|parent company|shareholder|beneficial owner)\b",r["label"],re.I)]
    return rows

def image_data(r):
    m=manifest(r)
    if m.get("media_type")!="image" or not re.fullmatch(r"[a-f0-9]{16}",m.get("dhash","")):
        raise ValueError("Image observation required")
    return m

def geo_observations(r):
    # Operator-imported public geographic feature observations in ordinary JSON sources.
    m=json.loads(r["text"])
    if not isinstance(m,dict) or m.get("schema")!=1 or m.get("type")!="public_geo_observations":
        raise ValueError("Public geographic observation record required")
    rows=m.get("observations")
    if not isinstance(rows,list) or len(rows)>200: raise ValueError("Invalid observations")
    for x in rows:
        if (set(x)!={"label","kind","lat","lon","date","locator"} or
            x["kind"] not in ("public landmark","public geographic feature","public infrastructure") or
            not isinstance(x["label"],str) or not isinstance(x["locator"],str) or
            type(x["lat"]) not in (int,float) or type(x["lon"]) not in (int,float) or
            not -90<=x["lat"]<=90 or not -180<=x["lon"]<=180):
            raise ValueError("Invalid public geographic observation")
        valid_date(x["date"])
    return rows

def domain_observations(r):
    m=json.loads(r["text"])
    if not isinstance(m,dict) or m.get("schema")!=1 or m.get("type")!="public_domain_observations": raise ValueError("Passive record required")
    rows=m.get("observations")
    if not isinstance(rows,list) or len(rows)>500: raise ValueError("Invalid observations")
    for x in rows:
        if (set(x)!={"domain","kind","value","date","locator"} or
            not isinstance(x["domain"],str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?",x["domain"]) or
            x["kind"] not in ("registration","certificate","dns","advisory") or
            not isinstance(x["value"],str) or len(x["value"])>1000 or not isinstance(x["locator"],str)):
            raise ValueError("Invalid passive record")
        valid_date(x["date"])
    return rows

def run(name,a,c):
    if name=="find_sources":
        # Only a fixed catalog category may enter the connected host method.
        categories={
          "legislation":["legislation"],"finance":["political finance","economic data"],
          "corporate":["companies"],"legal":["courts"],
          "archives":["archives and social"],"media":["news and verification","forensics"],
          "geospatial":["geopolitics","geospatial"],"cyber":["cyber"],
          "research":["research and technology"],"international_policy":["international policy"],"all":[]}
        wanted=categories[a["category"]]
        rows=registry("",200)
        if wanted:
            rows=[r for r in rows if r["category"] in wanted]
        return {"resources":paged(rows,a),"note":"Directory only; collect public records separately, not from the case host."}
    if c is None: raise PermissionError
    if name=="resolve_entity":
        q=norm(a["query"]); rows=[]
        for e in c["entities"]:
            n=norm(e["name"])
            if q==n or q==norm(e["id"]) or (q in n and len(q)>=3):
                rows.append({"entity":e,"match":"exact text" if q in (n,norm(e["id"])) else "partial text"})
        rows.sort(key=lambda x:x["match"]!="exact text")
        return {"candidates":paged(rows,a),"limitations":"Names and IDs alone cannot prove identity. No automatic merges."}
    if name=="find_document_origin":
        q=norm(a["query"]); rows=[]
        for s in c["sources"]:
            for i,p in enumerate(s["text"].split("\f"),1):
                # Match normalized whitespace and case, return actual page locator.
                pos=norm(p).find(q)
                if pos>=0:
                    rows.append({"source":ref(s,i),"match_normalized":q,
                                 "normalized_character_offset":pos})
                    break
        rows.sort(key=lambda x:(not bool(x["source"]["date"]),x["source"]["date"],x["source"]["id"]))
        return {"matches":paged(rows,a),"earliest_dated_match":next((r["source"] for r in rows if r["source"]["date"]),None),
                "limitations":"Earliest in this local collection only; undated and missing editions may predate it. Verify exact wording on the page."}
    if name in ("compare_documents","compare_filings"):
        out=compare_text(source(c,a["source_a"]),source(c,a["source_b"]),a)
        if name=="compare_filings": out["filing_note"]="Confirm identifiers, editions, reporting periods, amendments, and effective dates before interpreting changes."
        return out
    if name=="compare_redactions":
        l,r=source(c,a["source_a"]),source(c,a["source_b"])
        p,q=a.get("page_a",1),a.get("page_b",1)
        x,y=redaction_observations(l,p,a),redaction_observations(r,q,a)
        return {"a":ref(l),"b":ref(r),"a_original_page":p,"b_original_page":q,
                "a_markers":x["text_markers"],"b_markers":y["text_markers"],"a_observations":x,"b_observations":y,
                "limitations":"Explicit text markers and possible solid dark vector rectangles on inspected PDF pages only. False positives/negatives expected; scanned masks and nonrectangular drawings may be missed. Cannot infer hidden text or who redacted it. Inspect originals visually."}
    if name in ("hash_evidence","extract_metadata","verify_provenance","ocr","extract_keyframes","analyze_media"):
        s=source(c,a["source_id"]); base={"source":ref(s)}
        if name=="hash_evidence":
            return {**base,"text_sha256":digest(s["text"]),"text_matches":True,
                    "recorded_original_file_sha256":s.get("file_sha256"),"original_bytes_rechecked":False}
        if name=="verify_provenance":
            peers=[ref(x) for x in c["sources"] if x["id"]!=s["id"] and x["sha256"]==s["sha256"]]
            return {**base,"metadata":{k:s.get(k) for k in ("publisher","url","date","retrieved","origin","file_sha256","capture")},
                    "identical_text_records":paged(peers,a),"text_integrity":True,
                    "signature_verified":False,"limitations":"Recorded lineage and checksum only; no authenticity or C2PA signature attestation."}
        if name=="extract_metadata":
            return {**base,"catalog_metadata":descriptor(s),
                    "forensic_metadata":manifest(s).get("metadata",{}) if s.get("kind")=="local forensic observation" else None,
                    "limitations":"Recorded metadata; may be absent, editable or inaccurate."}
        if name=="ocr":
            p=a.get("page",1)
            if s.get("kind")=="collected public pdf":
                pages=s["text"].split("\f")
                ocr=json.loads(s.get("capture","{}")).get("local_ocr",{})
                if p not in ocr.get("pages",[]):
                    return {**base,"status":"not available","reason":"This page has no local OCR. Check the source text and original PDF."}
            else:
                m=manifest(s)
                if m.get("ocr_status")!="completed": return {**base,"status":"not available","reason":"Import an image or scanned PDF with operator OCR enabled."}
                pages=s["text"].split("\f")[1:]
            if not 1<=p<=len(pages): raise ValueError("Page unavailable")
            start=a.get("char_offset",0)
            if start>len(pages[p-1]): raise ValueError("Offset unavailable")
            return {**base,"status":"completed","ocr_page":p,"offset":start,"text":pages[p-1][start:start+4000],
                    "next_offset":start+4000 if start+4000<len(pages[p-1]) else None,
                    "limitations":"OCR is machine transcription; verify against the original image."}
        m=manifest(s)
        if name=="extract_keyframes":
            return {**base,"samples":paged(m.get("frames",[]),a),"sample_status":m.get("frame_status","not available"),
                    "limitations":"Operator-generated sampled frame fingerprints, not actual video frames or proof of event time."}
        return {**base,"observation":{k:v for k,v in m.items() if k!="frames"},
                "frame_count":len(m.get("frames",[])),"limitations":"Local technical observations, not a deepfake determination or evidence of authenticity."}
    if name=="compare_images":
        l,r=source(c,a["source_a"]),source(c,a["source_b"])
        x,y=image_data(l),image_data(r)
        d=(int(x["dhash"],16)^int(y["dhash"],16)).bit_count()
        return {"a":ref(l),"b":ref(r),"identical_recorded_file_hash":l["file_sha256"]==r["file_sha256"],
                "perceptual_hash_distance":d,"hash_bits":64,
                "limitations":"dHash is a coarse similarity signal, not proof of identity, origin, alteration or authenticity."}
    if name in ("trace_payments","audit_donations"): return money_rows(c,a,name=="audit_donations")
    if name in ("trace_ownership","map_connections"):
        rows=edge_rows(c,a.get("entity_id"),name=="trace_ownership")
        return {"edges":paged(rows,a),"limitations":"Documented ledger edges only. Label matching can include negated or historical ownership mentions. Direction is as recorded, not inferred. Review source and locator; no proof of motive or control."}
    if name=="find_shared_entities":
        x,y=a["entity_a"],a["entity_b"]
        if x==y: raise ValueError("Use distinct entities")
        def adjacent(k):
            result=defaultdict(list)
            for e in edge_rows(c,k):
                other=e["to"] if e["from"]==k else e["from"]
                result[other].append({"edge":e["id"],"source":e["source"],"locator":e.get("locator")})
            return result
        l,r=adjacent(x),adjacent(y)
        rows=[{"entity_id":k,"a_edges":l[k][:10],"b_edges":r[k][:10],"a_total":len(l[k]),"b_total":len(r[k])} for k in sorted(l.keys()&r.keys())]
        return {"shared":paged(rows,a),"limitations":"Shared documented neighbor only; not a direct relationship or collaboration."}
    if name=="build_timeline":
        rows=[]
        for s in c["events"]: rows.append({"type":"event",**s})
        for s in active(c["transactions"]): rows.append({"type":"transaction",**s})
        for s in c["sources"]:
            if s["date"]: rows.append({"type":"source publication","date":s["date"],"source":s["id"],"title":s["title"]})
        rows.sort(key=lambda v:(v["date"],v["type"],v["source"]))
        return {"timeline":paged(rows,a),"undated_sources":sum(not s["date"] for s in c["sources"]),
                "limitations":"Dates are as recorded; temporal proximity is not causation."}
    if name=="detect_contradictions":
        rows=[{"id":r["id"],"text":clipped(r["text"]),"status":r["status"],"evidence":[{"source":e["source"],"locator":e["locator"]} for e in r["evidence"]][:10]}
              for r in active(c["claims"]) if r["status"] in ("disputed","contradicted")]
        return {"flagged":paged(rows,a),"limitations":"Recorded disputes and contradictions only; absence is not proof of consistency. Review competing passages."}
    if name=="test_hypothesis":
        claim=record(c,"claims",a["claim_id"])
        alt=[{"id":r["id"],"text":clipped(r["text"]),"test":clipped(r["test"]),"source":r.get("source")} for r in c["alternatives"]]
        return {"claim":{"id":claim["id"],"text":clipped(claim["text"]),"status":claim["status"],
                         "evidence":[{"source":e["source"],"locator":e["locator"]} for e in claim["evidence"]][:20],
                         "superseded":claim not in active(c["claims"])},
                "alternatives":paged(alt,a),"independent_review_outstanding":not reviewed(c),
                "limitations":"Checklist for a falsification test, not an independent reviewer or verdict."}
    if name=="check_source_independence":
        claim=record(c,"claims",a["claim_id"])
        unique={e["source"]:source(c,e["source"]) for e in claim["evidence"]}
        groups=source_groups(unique.values())
        return {"claim_id":claim["id"],"record_count":len(unique),"possible_origin_groups":len(groups),
                "groups":paged([[ref(s) for s in g[:20]] for g in groups],a),
                "limitations":"Declared origins and exact hashes only; independently verify reporting lineage. Group count does not attest independence."}
    if name=="find_evidence_gaps":
        v=audit(c)
        missing=[{"source":s["id"],"missing":[k for k in ("date","retrieved","language") if not s.get(k)] + ([] if s.get("url") or s.get("file_sha256") else ["locator or original hash"])} for s in c["sources"]]
        return {"audit":v,"missing_source_fields":paged([x for x in missing if x["missing"]],a),
                "next_checks":c["next"][:10],"limitations":"Structural checks only; a passing audit cannot prove truth."}
    if name in ("compare_geospatial","compare_domain_records"):
        l,r=source(c,a["source_a"]),source(c,a["source_b"])
        if name=="compare_geospatial":
            x,y=geo_observations(l),geo_observations(r)
            rows=[]
            for i in x:
                for j in y:
                    if norm(i["label"])!=norm(j["label"]) or i["kind"]!=j["kind"]: continue
                    # Haversine distance, rounded to 1 km; only public features.
                    dlat=math.radians(j["lat"]-i["lat"]); dlon=math.radians(j["lon"]-i["lon"])
                    h=math.sin(dlat/2)**2+math.cos(math.radians(i["lat"]))*math.cos(math.radians(j["lat"]))*math.sin(dlon/2)**2
                    rows.append({"label":i["label"],"distance_km":round(6371*2*math.asin(math.sqrt(min(1,max(0,h))))),
                                 "a_date":i["date"],"b_date":j["date"],"a_locator":i["locator"],"b_locator":j["locator"]})
            note="Public geographic feature observations only. Approximate distance between reported coordinates; no individual tracking or current location inference."
        else:
            x,y=domain_observations(l),domain_observations(r)
            def pairs(rows): return {(z["domain"].casefold().rstrip("."),z["kind"],z["value"]):z for z in rows}
            aa,bb=pairs(x),pairs(y)
            rows=[{"state":"only in A","record":aa[k]} for k in sorted(aa.keys()-bb.keys())]+[{"state":"only in B","record":bb[k]} for k in sorted(bb.keys()-aa.keys())]
            note="Passive imported domain observations only; no lookup, scanning, exploitation or ownership inference. Coverage differences are not necessarily changes."
        return {"a":ref(l),"b":ref(r),"comparison":paged(rows,a),"limitations":note}
    raise ValueError("Unknown OSINT tool")
