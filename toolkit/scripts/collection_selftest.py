"""Synthetic collection tests: no case data, credentials or network."""
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import collector as c
import collector_mcp as cm
import evidence_packet as ep
import engine

class Response:
    status=200
    def __init__(self,body,headers=None):self.body=io.BytesIO(body);self.headers=headers or {"Content-Type":"application/json"}
    def read(self,n):return self.body.read(n)
    def __enter__(self):return self
    def __exit__(self,*_):pass
class FakeOp:
    def __init__(self,raw=b'{"results":[]}',headers=None):self.raw=raw;self.headers=headers;self.requests=[]
    def open(self,req,timeout):
        self.requests.append(req)
        if req.full_url.endswith("/robots.txt"):return Response(b"User-agent: *\nDisallow: /private",{"Content-Type":"text/plain"})
        return Response(self.raw,self.headers)
class TestCollection(unittest.TestCase):
    def test_catalog(self):
        rows=c.inventory();self.assertEqual(len(rows),131)
        self.assertEqual(len({r["id"] for r in rows}),131)
        self.assertEqual(len(c.ROUTES),54)
        with (c.ROOT/"assets"/"collection-status.csv").open() as f:status=list(csv.DictReader(f))
        self.assertEqual({r["id"] for r in rows},{r["id"] for r in status})
        for sid,r in c.ROUTES.items():
            with self.subTest(route=sid):
                planned=c.build(sid,r["example"]);self.assertTrue(planned["url"].startswith("https://"))
                self.assertIn(planned["method"],("GET","POST"))
    def test_cia_directory(self):
        row=next(r for r in c.inventory_status() if r["id"]=="R121")
        self.assertEqual(row["mode"],"document")
        self.assertEqual(row["name"],engine.registry("CIA",1)[0]["name"])
        req={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{
            "name":"blume_collection_list","arguments":{"offset":120,"limit":1}}}
        data=json.loads(cm.reply(req,{"ready":True})["result"]["content"][0]["text"])
        self.assertEqual(data["records"],[row])
        with (c.ROOT/"assets"/"collection-status.csv").open() as f:
            self.assertEqual(next(r for r in csv.DictReader(f) if r["id"]=="R121"),row)

    @patch.object(c,"_cia_next",0)
    @patch.object(c.time,"monotonic",return_value=50)
    @patch.object(c.time,"sleep")
    def test_cia_capture(self,sleep,clock):
        url="https://www.cia.gov/readingroom/docs/CIA-RDP00-001A000001-1.pdf"
        spec=c.build("R121","cia-rdp00-001a000001-1")
        self.assertEqual(spec,c.build("R121",url+"#page=3",direct=True))
        self.assertEqual(spec["url"],url)
        long_id="CIA-RDP00T00000R000000000000-0"
        self.assertEqual(c.build("R121",long_id)["url"],c.cia.BASE+long_id+".pdf")
        self.assertTrue(spec["direct"])
        raw=b"%PDF-1.4\nsynthetic\n%%EOF\n"
        op=FakeOp(raw,{"Content-Type":"application/pdf"})
        packet=c.collect(spec,op=op)
        self.assertEqual([r.full_url for r in op.requests],["https://www.cia.gov/robots.txt",url])
        sleep.assert_called_once_with(10)
        self.assertEqual(ep.load_bytes(json.dumps(packet).encode())[1],raw)
        linked="https://www.cia.gov/resources/csi/static/example%20history.pdf"
        self.assertEqual(c.collect(c.build("R121",linked),op=op)["requested_url"],linked)
        self.assertEqual(sleep.call_count,3)
        for fields in ({"media_type":"text"},{"requested_url":url+"?a=1"},
                       {"requested_url":url.replace("/docs/","/search/")},
                       {"requested_url":url.replace("www.cia.gov","example.org")}):
            with self.assertRaises(ValueError):ep.load_bytes(json.dumps(dict(packet,**fields)).encode())
        for bad in (raw[:-6],b"<html>login</html>"):
            with self.assertRaises(c.CollectionError):
                c.collect(spec,op=FakeOp(bad,{"Content-Type":"application/pdf"}))

    def test_cia_boundary(self):
        root="https://www.cia.gov/readingroom/"
        for term in ("historical research",root+"search/test.pdf",root+"request/form.pdf",
                     root+"docs/test.json",root+"docs/dir/name.pdf",root+"docs/%2E%2E%2Fbad.pdf",
                     root+"docs/test.pdf?key=1",root+"docs/test.pdf#query",
                     "https://www.cia.gov.example.org/readingroom/docs/test.pdf"):
            with self.assertRaises(c.CollectionError):c.build("R121",term,direct=True)
        url=root+"docs/test.pdf"
        with self.assertRaises(c.CollectionError):c.build("R121",url,page=2)
        with self.assertRaises(c.CollectionError):c.build("R121-other",url,direct=True)
        with patch.object(c,"_cia_next",0), patch.object(c,"request",
            return_value=(b"User-agent: *\nDisallow: /readingroom/",{"Content-Type":"text/plain"})) as wire:
            with self.assertRaises(c.CollectionError):c.collect(c.build("R121",url),op=FakeOp())
            wire.assert_called_once()

    @unittest.skipUnless(ep.find_spec("fitz"),"Optional PDF renderer not installed")
    @patch.object(c,"_cia_next",0)
    @patch.object(c.time,"sleep")
    def test_cia_mixed_scans(self,sleep):
        import fitz, forensics, osint_tools
        with fitz.open() as doc:
            doc.new_page().insert_text((60,60),"Selectable text")
            doc.new_page()
            raw=doc.tobytes()
        spec=c.build("R121","https://www.cia.gov/resources/csi/static/test.pdf")
        packet=c.collect(spec,op=FakeOp(raw,{"Content-Type":"application/pdf"}))
        with tempfile.TemporaryDirectory() as d, patch.object(ep,"guard",return_value=True), \
             patch.object(forensics,"guard",return_value=True), \
             patch.object(forensics,"capabilities",return_value={"tesseract":True}), \
             patch.object(forensics,"_ocr_png",return_value="Synthetic scan") as ocr:
            path=Path(d)/"sample.blumeevidence"
            c.save_packet(packet,path)
            original=path.read_bytes()
            src=ep.as_source(path,"S1","Synthetic","Synthetic",confirm_ocr=lambda _:False)
            ocr.assert_not_called()
            self.assertEqual(src["text"],"Selectable text\f"+ep.NO_TEXT)
            src=ep.as_source(path,"S1","Synthetic","Synthetic",confirm_ocr=lambda _:True)
            ocr.assert_called_once()
            self.assertEqual(src["text"],"Selectable text\fSynthetic scan")
            self.assertEqual(src["file_sha256"],hashlib.sha256(raw).hexdigest())
            self.assertEqual(original,path.read_bytes())
            self.assertEqual(json.loads(src["capture"])["local_ocr"]["pages"],[2])
            case=engine.apply(engine.new_case("Demo","Test?"),{"revision":0,"sources":[src]})
            self.assertEqual(osint_tools.run("ocr",{"source_id":"S1","page":2},case)["text"],"Synthetic scan")
            self.assertEqual(osint_tools.run("ocr",{"source_id":"S1","page":1},case)["status"],"not available")
            self.assertEqual(ep._scan_text(b"", "\f".join([ep.NO_TEXT]*41),lambda _:True)[1],[])
    def test_packet_roundtrip(self):
        spec=c.build("R008","synthetic public term")
        mock=FakeOp(b'{"results":[{"title":"Synthetic regulation"}]}')
        p=c.collect(spec,op=mock);self.assertEqual(len(mock.requests),1)
        self.assertEqual(p["file_sha256"],hashlib.sha256(base64.b64decode(p["payload_base64"])).hexdigest())
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"synthetic.blumeevidence";c.save_packet(p,path)
            with self.assertRaises(c.CollectionError):c.save_packet(p,path)
            with patch.object(ep,"guard",return_value=True):
                source=ep.as_source(path,"S1","Synthetic public record","Test origin")
            case=engine.new_case("Synthetic record","What is in this fictional document?")
            case=engine.apply(case,{"revision":0,"sources":[source]})
            self.assertIn("Synthetic regulation",case["sources"][0]["text"])
            self.assertEqual(json.loads(case["sources"][0]["capture"])["file_sha256"],p["file_sha256"])
            tampered=dict(p,payload_base64=base64.b64encode(b"changed").decode())
            with self.assertRaises(ValueError):ep.load_bytes(json.dumps(tampered).encode())
    def test_failure_modes(self):
        for url in ("http://docs.house.gov/test.pdf","https://docs.house.gov@evil.org/test.pdf","https://127.0.0.1/test.pdf","https://evil.org/file.pdf","https://docs.house.gov/test.pdf?token=foo"):
            with self.assertRaises(c.CollectionError):c.build("R004",url,direct=True)
        spec=c.build("R004","https://docs.house.gov/private/a.pdf",direct=True)
        mock=FakeOp(b"%PDF-1.5 sample",{"Content-Type":"application/pdf"})
        with self.assertRaises(c.CollectionError):c.collect(spec,op=mock)
        self.assertEqual(len(mock.requests),1)
        with self.assertRaises(c.CollectionError):c.build("R086","example")
        with self.assertRaises(c.CollectionError):c.collect(c.build("R008","example"),op=FakeOp(b"<html>login</html>",{"Content-Type":"text/html"}))
        spec=c.build("R001","119:hr:1")
        with patch.dict(os.environ,{"BLUME_DATA_GOV_KEY":"TEST_SECRET_NOT_REAL"}):
            with self.assertRaises(c.CollectionError):c.collect(spec,op=FakeOp(b'{"key":"TEST_SECRET_NOT_REAL"}'))
            packet=c.collect(spec,op=FakeOp())
            self.assertNotIn("TEST_SECRET_NOT_REAL",json.dumps(packet))
    def test_payload_and_provenance_hardening(self):
        for raw,typ in [(b"<not XML","xml"),(b'{"value":NaN}',"json"),(b'{"status":"error"}',"json"),(b'42',"ndjson"),(b"not csv","csv")]:
            with self.assertRaises(c.CollectionError):c.verify_payload(raw,typ,"text/plain")
        p=c.collect(c.build("R008","synthetic"),op=FakeOp())
        for fields in ({"publisher":"Invented"},{"requested_url":"https://127.0.0.1/file"},{"resource_id":"R999"},{"request_body":{"api_key":"fake"}},{"response_headers":{"Content-Type":None,"ETag":"","Last-Modified":"","Date":""}}):
            with self.assertRaises(ValueError):ep.load_bytes(json.dumps(dict(p,**fields)).encode())
        with patch.dict(os.environ,{"BLUME_DATA_GOV_KEY":"FAKE_HEADER_SECRET"}):
            with self.assertRaises(c.CollectionError):c.collect(c.build("R001","119:hr:1"),op=FakeOp(headers={"Content-Type":"application/json","ETag":"FAKE_HEADER_SECRET"}))
    def test_mcp_operator_scope(self):
        state={}
        end=cm.reply({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},state)
        self.assertEqual(end["result"]["serverInfo"]["name"],"blume-public-collection")
        cm.reply({"jsonrpc":"2.0","method":"notifications/initialized"},state)
        listed=cm.reply({"jsonrpc":"2.0","id":2,"method":"tools/list"},state)
        self.assertEqual(len(listed["result"]["tools"]),22)
        with patch.object(cm,"approved_collect",return_value={"status":"cancelled"}) as fake:
            req={"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"blume_public_collect","arguments":{"resource":"R008","term":"synthetic","vault_path":"x"}}}
            self.assertIn("error",cm.reply(req,state));fake.assert_not_called()
            del req["params"]["arguments"]["vault_path"]
            out=cm.reply(req,state);self.assertIn("cancelled",out["result"]["content"][0]["text"]);fake.assert_called_once()

if __name__=="__main__":unittest.main(verbosity=2)
