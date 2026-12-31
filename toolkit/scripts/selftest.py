"""Synthetic regression suite. No real cases, network calls or credentials."""
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import blume_mcp as m
import engine
import forensics

def fixture():
    # Fictional organizations and invented records only.
    def s(i,text,when="2026-01-02",origin="example origin",kind="local document",**kw):
        return dict(id=i,title="Synthetic "+i,publisher="Example publisher",origin=origin,date=when,url="",
                    retrieved="2026-01-03",kind=kind,text=text,**kw)
    rawhash="a"*64
    def obs(i,hash_=rawhash,dh="0000000000000000",media="image",pages=""):
        manifest={"schema":1,"media_type":media,"file_sha256":hash_,"metadata":{"width":90,"height":80},
                  "dhash":dh,"ocr_status":"completed","frames":[{"sample_index":0,"dhash":dh}],
                  "frame_status":"sampled"}
        return s(i,json.dumps(manifest)+("\f"+pages if pages else ""),kind="local forensic observation",file_sha256=hash_)
    def geo(i,lat):
        return s(i,json.dumps({"schema":1,"type":"public_geo_observations","observations":[
          {"label":"Example public monument","kind":"public landmark","lat":lat,"lon":0,"date":"2026-01-02","locator":"p. 1"}]}))
    def dns(i,value):
        return s(i,json.dumps({"schema":1,"type":"public_domain_observations","observations":[
          {"domain":"example.org","kind":"certificate","value":value,"date":"2026-01-02","locator":"p. 1"}]}))
    c=engine.new_case("Synthetic test","What changed in fictional records?")
    src=[s("S1","Example public text. Alpha [REDACTED].","2026-01-01"),s("S2","Example public text. Beta [WITHHELD].",origin="second origin"),
         s("S3","Example public text. Alpha [REDACTED].",origin="third declared origin"),
         obs("I1",pages="Example OCR text"),obs("I2","b"*64,"0000000000000001"),
         obs("V1",media="video"),geo("G1",0),geo("G2",1),dns("D1","old"),dns("D2","new")]
    entities=[{"id":i,"name":n,"kind":"Organization"} for i,n in [("A","Example Alpha"),("B","Example Beta"),("C","Example Common")]]
    links=[{"id":"L1","from":"A","to":"C","label":"owns","date":"2026-01-01","source":"S1","locator":"p. 1"},
           {"id":"L2","from":"B","to":"C","label":"reported partner","date":"2026-01-02","source":"S2"}]
    tx=[{"id":"T1","payer":"A","payee":"B","kind":"employee","date":"2026-01-01","cents":1000,"source":"S1"},
        {"id":"T2","payer":"A","payee":"B","kind":"employee","date":"2026-01-02","cents":1200,"source":"S2","replaces":"T1"},
        {"id":"T3","payer":"A","payee":"B","kind":"employee","date":"2026-01-02","cents":-200,"source":"S2"}]
    return engine.apply(c,{"revision":0,"sources":src,"entities":entities,"links":links,"transactions":tx,
      "events":[{"id":"E1","date":"2026-01-01","text":"Example event","source":"S1"}],
      "claims":[{"id":"C1","text":"Example claim","status":"disputed","reason":"Conflicting example records",
                 "evidence":[{"source":sid,"quote":"Example public text.","locator":"p. 1"} for sid in ("S1","S2","S3")]}],
      "alternatives":[{"id":"ALT","text":"Independent alternative","test":"Inspect original pages"}]})

class TestTools(unittest.TestCase):
    def setUp(self): self.c=fixture()
    def call(self,name,args=None,case=True):
        t=next(t for t in m.GENERAL+m.PRIVATE if t["name"]=="blume_"+name)
        out=m._call(self.c if case else None,t,args or {})
        self.assertFalse(out["isError"],f"{name}: {out}")
        return json.loads(out["content"][0]["text"])
    def test_all_tools(self):
        calls={
          "methods":{},"registry":{"query":"Congress"},"find_sources":{"category":"corporate"},"collection_catalog":{"mode":"all"},
          "overview":{},"records":{"collection":"sources"},"source":{"id":"S1"},"search":{"query":"Example"},
          "money":{},"audit":{},"history":{},"resolve_entity":{"query":"Example Alpha"},
          "find_document_origin":{"query":"Example public text"},"ocr":{"source_id":"I1"},
          "extract_metadata":{"source_id":"I1"},"compare_documents":{"source_a":"S1","source_b":"S2"},
          "compare_redactions":{"source_a":"S1","source_b":"S2"},"verify_provenance":{"source_id":"S1"},
          "hash_evidence":{"source_id":"S1"},"trace_payments":{"entity_id":"A"},
          "compare_filings":{"source_a":"S1","source_b":"S2"},"trace_ownership":{"entity_id":"A"},
          "audit_donations":{},"map_connections":{"entity_id":"A"},"find_shared_entities":{"entity_a":"A","entity_b":"B"},
          "build_timeline":{},"detect_contradictions":{},"extract_keyframes":{"source_id":"V1"},
          "compare_images":{"source_a":"I1","source_b":"I2"},"analyze_media":{"source_id":"V1"},
          "test_hypothesis":{"claim_id":"C1"},"check_source_independence":{"claim_id":"C1"},
          "find_evidence_gaps":{},"compare_geospatial":{"source_a":"G1","source_b":"G2"},
          "compare_domain_records":{"source_a":"D1","source_b":"D2"}}
        self.assertEqual(set(calls),{t["name"][6:] for t in m.GENERAL+m.PRIVATE if t not in m.ANALYTICS})
        for k,v in calls.items():
            with self.subTest(tool=k): self.call(k,v,case=k not in ("methods","registry","find_sources","collection_catalog"))
    def test_cia_catalog(self):
        row=self.call("registry",{"query":"CIA"},case=False)[0]
        self.assertEqual(row["id"],"R121")
        self.assertIn(row,self.call("find_sources",{"category":"archives","limit":20},case=False)["resources"]["records"])
        routes=self.call("collection_catalog",{"mode":"document","offset":40},case=False)
        self.assertIn(row["id"],[r["id"] for r in routes["records"]])
    def test_reconciliation(self):
        self.assertEqual(self.call("find_sources",{"category":"international_policy"},case=False)["resources"]["total"],10)
        self.assertEqual(self.call("trace_payments",{"entity_id":"A"})["net_cents"],1000)
        self.assertEqual(self.call("audit_donations")["refund_cents"],200)
        self.assertEqual(self.call("find_document_origin",{"query":"Example public text"})["earliest_dated_match"]["id"],"S1")
        self.assertEqual(self.call("check_source_independence",{"claim_id":"C1"})["possible_origin_groups"],2)
        self.assertEqual(self.call("compare_images",{"source_a":"I1","source_b":"I2"})["perceptual_hash_distance"],1)
        self.assertEqual(self.call("compare_geospatial",{"source_a":"G1","source_b":"G2"})["comparison"]["records"][0]["distance_km"],111)
        self.assertEqual(self.call("compare_redactions",{"source_a":"S1","source_b":"S2"})["a_markers"]["total"],1)
        self.assertEqual(self.call("find_shared_entities",{"entity_a":"A","entity_b":"B"})["shared"]["records"][0]["entity_id"],"C")
    def test_transitive_origin_warning(self):
        c=fixture()
        # S1/S3 share text, S1/S2 share origin. Separate metadata counts alone overstate independence.
        c["sources"][1]["origin"]=c["sources"][0]["origin"]
        c["claims"][0]["status"]="corroborated"
        engine.validate(c)  # Old vaults remain readable.
        self.assertTrue(any("separate evidence families" in v for v in engine.audit(c)["issues"]))
        self.assertIn("C1",engine.audit(c)["unresolved"])
        self.assertEqual(len(engine.source_groups(c["sources"][:3])),1)
    def test_guard_and_validation(self):
        for x in (False,None,1):
            # Literal True is required before any input is read.
            m.serve(self.c,lambda: x)
        sealed=dict(self.c,privacy="sealed")
        with self.assertRaises(PermissionError): m.serve(sealed,lambda:True)
        with self.assertRaises(PermissionError): m.serve(self.c)
        t=next(t for t in m.PRIVATE if t["name"]=="blume_ocr")
        for args in ({"source_id":"../../secret"},{"source_id":"I1","page":True},{"source_id":"I1","path":"/tmp/x"}):
            self.assertTrue(m._call(self.c,t,args)["isError"])
        self.assertTrue(m._call(None,t,{"source_id":"I1"})["isError"])
        self.assertTrue(m._call(self.c,t,{"source_id":"I1","char_offset":99999})["isError"])
        pay=next(t for t in m.PRIVATE if t["name"]=="blume_trace_payments")
        self.assertTrue(m._call(self.c,pay,{"from_date":"2026-W01-1"})["isError"])
    def test_stdio_catalog(self):
        script=Path(m.__file__)
        requests=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},
                  {"jsonrpc":"2.0","method":"notifications/initialized"},
                  {"jsonrpc":"2.0","id":2,"method":"tools/list"},
                  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"blume_ocr","arguments":{"source_id":"I1"}}}]
        result=subprocess.run([sys.executable,"-B",str(script)],input="\n".join(map(json.dumps,requests))+"\n",text=True,capture_output=True,check=True,timeout=10)
        rows=list(map(json.loads,result.stdout.splitlines()))
        self.assertEqual(len(rows[1]["result"]["tools"]),4)
        self.assertIn("error",rows[2])
        self.assertNotEqual(subprocess.run([sys.executable,"-B",str(script),"bogus"],capture_output=True,timeout=10).returncode,0)
    def test_protected_protocol_guard_recheck(self):
        # Fake streams and a synthetic ledger only. Never bypass a real case guard.
        class Fake:
            def __init__(self,data=b""): self.buffer=io.BytesIO(data)
        req={"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
        inp=Fake((json.dumps(req)+"\n").encode()); out=Fake()
        checks=iter([True,True,True,False])
        with patch.object(m.sys,"stdin",inp),patch.object(m.sys,"stdout",out):
            m.serve(self.c,lambda:next(checks))
        self.assertEqual(out.buffer.getvalue(),b"")
    def test_media_synthetic(self):
        caps=forensics.capabilities()
        if not caps["Pillow"]: self.skipTest("Optional Pillow unavailable")
        from PIL import Image,ImageDraw
        img=Image.new("RGB",(600,180),"white"); d=ImageDraw.Draw(img)
        d.text((20,50),"SYNTHETIC EXAMPLE",fill="black",font_size=36)
        b=io.BytesIO();img.save(b,format="PNG")
        # Only synthetic bytes are passed while simulating operator isolation.
        with patch.object(forensics,"guard",return_value=True):
            result,pages=forensics.inspect_bytes(b.getvalue(),"image",caps["tesseract"])
            self.assertEqual(result["file_sha256"],engine.digest(b.getvalue()))
            self.assertEqual(len(result["dhash"]),16)
            if caps["tesseract"]:
                self.assertEqual(result["ocr_status"],"completed")
                self.assertIn("SYNTHETIC",pages[0].upper())
            if caps["pypdf"]:
                pdf=io.BytesIO();img.save(pdf,format="PDF")
                result,pages=forensics.inspect_bytes(pdf.getvalue(),"pdf",False)
                self.assertEqual(result["metadata"]["pages"],1)
                if caps["PyMuPDF"]:
                    import fitz
                    with fitz.open() as doc:
                        p=doc.new_page()
                        p.draw_rect(fitz.Rect(30,40,160,60),color=(0,0,0),fill=(0,0,0))
                        observed,_=forensics.inspect_bytes(doc.tobytes(),"pdf",False)
                        self.assertEqual(observed["vector_mask_candidates"][0]["count"],1)
                if caps["PyMuPDF"] and caps["tesseract"]:
                    m2,pages=forensics.inspect_bytes(pdf.getvalue(),"pdf",True)
                    self.assertIn("SYNTHETIC",pages[0].upper())
            if caps["ffmpeg"] and caps["ffprobe"]:
                import shutil
                video=subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=c=red:s=64x64:r=1",
                        "-t","12","-c:v","mpeg4","-f","matroska","pipe:1"],capture_output=True,check=True,timeout=15).stdout
                result,_=forensics.inspect_bytes(video,"video",False)
                self.assertGreaterEqual(len(result["frames"]),1)

if __name__=="__main__": unittest.main(verbosity=2)
