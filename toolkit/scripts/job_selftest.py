"""Offline regression coverage for the public job queue, MCP and batch import."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from itertools import count
import unittest
from urllib.error import HTTPError
from contextlib import ExitStack
import collector as c
import collector_mcp as server
import collection_jobs as jobs
import job_tools as tools
import import_batch
import engine
import evidence_packet as ep
from collection_selftest import FakeOp

A={"resource":"R008","term":"test"}
B={"resource":"R071","term":"sample"}

def rpc(name,args):
    return server.reply({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}},{"ready":True})

class Queue(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.root=Path(self.stack.enter_context(TemporaryDirectory()))
        self.stack.enter_context(patch.object(jobs.time,"sleep"))
        self.op=self.stack.enter_context(patch.object(c,"opener",return_value=FakeOp()))
        self.stack.enter_context(patch.object(ep,"guard",return_value=True))
        self.stack.enter_context(patch.object(import_batch,"guard",return_value=True))

    def test_preview_and_limits(self):
        plan=jobs.prepare([dict(A,pages=3),A,B])
        self.assertEqual(len(plan["requests"]),4)
        self.assertIn("page=3",jobs.review(plan))
        self.assertEqual(jobs.execute(plan,self.root,lambda _:False)["status"],"cancelled")
        self.assertFalse(list(self.root.iterdir()))
        for bad in [dict(A,term="x?token=secret"),dict(A,page=True),dict(A,pages=9),dict(A,folder="temp"),
                    dict(A,resource="R009",term="-",pages=2),dict(A,resource="R003",mode="document",term="https://example.org/a.pdf")]:
            with self.assertRaises(c.CollectionError):jobs.prepare([bad])
        with self.assertRaises(c.CollectionError):jobs.prepare([dict(A,pages=5),B],12)
        plan["requests"][0]["url"]="https://example.org"
        with self.assertRaises(c.CollectionError):jobs.execute(plan,self.root,lambda _:True)
        self.op.assert_not_called()

    def test_mcp(self):
        t=server.TOOLS
        self.assertEqual(len(t),len(set(r["name"] for r in t)))
        self.assertTrue({x["name"] for x in t}>=tools.NAMES)
        for args in ({"items":[A],"path":"a"},{"items":[dict(A,token="a")]},{"items":[]},{"items":[A],"rounds":False}):
            self.assertIn("error",rpc(tools.RUN["name"],args))
        result=rpc(tools.PREVIEW["name"],{"items":[A,A,B],"rounds":2})["result"]
        self.assertEqual(json.loads(result["content"][0]["text"])["max_requests"],4)
        with patch.object(tools,"run",return_value={"status":"cancelled"}) as run:
            self.assertIn("cancelled",rpc(tools.RUN["name"],{"items":[A]})["result"]["content"][0]["text"])
            run.assert_called_once()
        self.op.assert_not_called()

    def test_recipes(self):
        values=dict(bill="119:hr:1",query="example",package_id="BILLS-117hr1ih",cik="1",organization="Example",
                    start="2024-01-01",end="2024-03-01",index="CC-MAIN-2025-05",url="https://example.org/",
                    candidate="H0XX00000",cycle="2026",committee="C00000000",post_uri=tools.social_routes._EXAMPLE)
        for k,(_,fields,_) in tools.RECIPES.items():
            with self.subTest(k=k):
                plan=tools.make_plan("blume_collect_"+k,{f:values[f] for f in fields})
                self.assertGreaterEqual(len(plan["requests"]),2)
        self.op.assert_not_called()

    def test_watch(self):
        self.op.side_effect=[FakeOp(),FakeOp(),FakeOp(b'{"results":[{"id":2}]}')]
        result=jobs.execute(jobs.prepare([A],3),self.root,lambda _:True)
        self.assertEqual(result["counts"],dict(new=1,unchanged=1,changed=1))
        self.assertEqual(result["empty_responses"],2)
        folder=next(self.root.iterdir())
        self.assertEqual(len(list(folder.glob("*.blumeevidence"))),2)
        self.assertEqual(len(list(folder.glob("*.receipt"))),3)
        self.assertNotIn(str(folder),json.dumps(result))
        case=engine.new_case("Demo","Public records?")
        get=lambda:import_batch.batch_patch(case,folder,lambda:"S"+str(next(self.n)),lambda _:True,lambda _:None)
        self.n=count()
        case=engine.apply(case,get())
        self.assertEqual(len(case["sources"]),2)
        self.assertIsNone(get())
        new=jobs.replay(folder)
        self.op.side_effect=None
        continued=jobs.execute(new,self.root,lambda _:True,folder)
        self.assertEqual(continued["counts"],{"changed":1,"unchanged":2})
        bad=next(folder.glob("*.blumeevidence"))
        bad.write_bytes(b"{}")
        with self.assertRaises(ValueError):get()
        with self.assertRaises(ValueError):jobs.execute(new,self.root,lambda _:True,folder)

    def test_window(self):
        def capture(*rows):
            return FakeOp(json.dumps({"results":[dict(document_number=k,title=t) for k,t in rows]}).encode())
        self.op.side_effect=[capture(("a","old"),("b","same")),capture(("a","updated"),("c","new"))]
        out=jobs.execute(jobs.prepare([A],2),self.root,lambda _:True)
        self.assertEqual(out["latest"][0]["window_delta"],{"entered":1,"left_window":1,"row_changed":1})
        self.assertNotIn("updated",json.dumps(out))
        self.assertEqual(len(jobs.prepare([{"resource":r,"term":"https://example.org"} for r in ("R083","R105")])["requests"]),1)

    def test_denial(self):
        denied=FakeOp()
        denied.open=lambda *a,**kw:(_ for _ in ()).throw(HTTPError("https://example.org",429,"no",{},None))
        self.op.side_effect=[denied,FakeOp()]
        result=jobs.execute(jobs.prepare([dict(A,pages=3),B]),self.root,lambda _:True)
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["counts"],{"failed":1,"skipped":2,"new":1})
        self.assertEqual(result["latest"][0]["reason"],"http_429")
        self.assertEqual(self.op.call_count,2)

    def test_collect_to_cross_platform(self):
        from blume_mcp import _run
        from social_routes_selftest import response
        plan=tools.make_plan("blume_collect_public_discussion",{"query":"example"})
        data=[response(x) for x in plan["requests"]]
        data[1]["hits"]=[]
        data[2]["posts"][0]["record"]["text"]="Example"
        self.op.side_effect=[FakeOp(json.dumps(row).encode()) for row in data]
        summary=jobs.execute(plan,self.root,lambda _:True)
        self.assertEqual(summary["counts"],{"new":3})
        self.assertEqual(summary["empty_responses"],1)
        self.assertNotIn("Example",json.dumps(summary))
        ids=count()
        case=engine.new_case("Test","Synthetic?")
        patch_data=import_batch.batch_patch(case,next(self.root.iterdir()),lambda:"S"+str(next(ids)),lambda _:True,lambda _:None)
        out=engine.apply(case,patch_data)
        self.assertEqual(len(out["sources"]),3)
        self.assertEqual(_run("blume_social_phrase_origin",{"query":"example"},out)["total"],2)

    def test_conditional(self):
        stamp="Mon, 12 Oct 2026 11:20:00 GMT"
        raw=b'{"posts":[{"no":1,"resto":0,"time":1234,"com":"Sample"}]}'
        first=FakeOp(raw,{"Last-Modified":stamp,"Content-Type":"application/json"})
        second=FakeOp()
        def unchanged(req,timeout):
            self.assertEqual(req.get_header("If-modified-since"),stamp)
            raise HTTPError(req.full_url,304,"Unchanged",{},None)
        second.open=unchanged
        self.op.side_effect=[first,second]
        with patch.object(c,"_forum_next",0),patch.object(c,"_modified",{}):
            out=jobs.execute(jobs.prepare([{"resource":"R122","term":"test:1"}],2),self.root,lambda _:True)
        self.assertEqual(out["counts"],{"new":1,"unchanged":1})

    def test_invalid_payload(self):
        self.op.return_value=FakeOp(b'{"error":"fake secret"}')
        out=jobs.execute(jobs.prepare([A]),self.root,lambda _:True)
        self.assertEqual(out["counts"],{"failed":1})
        self.assertNotIn("fake secret",json.dumps(out))
        self.assertFalse(list(self.root.glob("*/*.blumeevidence")))

if __name__=="__main__":unittest.main()
