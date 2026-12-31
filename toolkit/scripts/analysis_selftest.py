"""Synthetic end-to-end coverage. No real sources, live media or API calls."""
import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import analysis_tools as at
import social_import as si
import social_metadata as sm
import blume_mcp as m
import blume,engine,dispatch,collector,collector_mcp,evidence_packet,drive_evidence
from collection_selftest import FakeOp
from copy import deepcopy

WHEN="2026-02-01T19:01:00Z"
URI="at://did:plc:"+"a"*24+"/app.bsky.feed.post/3aaaaaaaaaaaa"
def samples():
    return [
        dict(platform="bluesky",post_id="1",key="p1",author="Org",thread="t1",at="2026-02-01T12:00:00-05:00",captured=WHEN,
             links=["https://example.org/v2"],url="https://example.org/posts/1",media=["a"*64],language="en",metrics={"likes":4},
             text='sample "test" #sample @sample <script>alert(0)</script>'),
        dict(platform="reddit",post_id="2",key="p2",thread="t2",at="2026-02-01T18:00:00Z",quote_of="p1",
             text="sample test #sample",metrics={"likes":8},client="Example",links=["https://example.org/posts/1"]),
        dict(platform="bluesky",post_id="1",key="p3",author="Org",thread="t1",at="2026-02-01T17:00:00Z",captured="2026-02-02T20:00:00Z",
             text="updated sample",edit_of="p1",metrics={"likes":15}),
        dict(platform="forum",post_id="3",key="p4",at="2026-02-01T17:10:00Z",captured="2026-02-01T15:00:00Z",
             text='sample "test" #sample @sample <script>alert(0)</script>')]
def fixture():
    sources=[dict(id="S1",title="Public discussion",origin="Example",publisher="Example",date="2026-02-01",url="",
                 kind="public social records",text=si.encode(samples()))]
    for i,body in [(2,"Version one"),(3,"Version two\fsample wording")]:
        sources.append(dict(id="S"+str(i),title="Publication",origin="Demo",publisher="Publisher",date=f"2026-02-0{i}",
                            url=f"https://example.org/v{i-1}",text=body))
    return engine.apply(engine.new_case("Test","What changed?"),dict(revision=0,sources=sources+drive_evidence.demo_sources(),
          entities=[dict(id=i,name=i,kind="organization") for i in ("A","B")],
          links=[dict(id="L1",**{"from":"A","to":"B"},label="published",date="2026-02-03",source="S3")],
          transactions=[dict(id="T",payer="A",payee="B",kind="other",source="S3",cents=200,date="2026-02-03")],
          claims=[dict(id="C",text="A sample",status="unconfirmed",reason="demo",evidence=[dict(source="S1",quote="sample",locator="posts[0]")])]))
class Tests(unittest.TestCase):
    def setUp(self):
        self.c=fixture()
        self.posts=si.extract(self.c)

    def test_full_stdio(self):
        calls={prefix+suffix:args for mod,prefix in at.MODULES for suffix,args in mod.EXAMPLES.items()}
        self.assertEqual(set(calls),set(at.REGISTRY))
        allnames=[t["name"] for t in m.GENERAL+m.PRIVATE+collector_mcp.TOOLS]
        self.assertGreaterEqual(len(m.GENERAL+m.PRIVATE),100)
        self.assertEqual(len(set(allnames)),len(allnames))
        msgs=[dict(id=1,method="initialize",params={"protocolVersion":"2025-11-25"}),
              dict(method="notifications/initialized"),dict(id=2,method="tools/list")]
        for i,(name,args) in enumerate(calls.items(),3):
            msgs.append(dict(id=i,method="tools/call",params=dict(name="blume_"+name,arguments=args)))
        class Fake:
            def __init__(self,data=b""):self.buffer=io.BytesIO(data)
        source=Fake("".join(json.dumps(dict(t,jsonrpc="2.0"))+"\n" for t in msgs).encode())
        target=Fake()
        before=deepcopy(self.c)
        with patch.object(m.sys,"stdin",source),patch.object(m.sys,"stdout",target):
            m.serve(self.c,lambda:True)
        replies=list(map(json.loads,target.buffer.getvalue().splitlines()))
        self.assertEqual(len(replies),len(calls)+2)
        self.assertEqual(len(replies[1]["result"]["tools"]),len(m.GENERAL+m.PRIVATE))
        for n,r in zip(calls,replies[2:]):
            with self.subTest(n=n):
                self.assertFalse(r["result"]["isError"],r)
                result=json.loads(r["result"]["content"][0]["text"])
                self.assertIn("total",result)
        self.assertEqual(before,self.c)

    def test_separation(self):
        for tool in m.ANALYTICS:
            args=at.REGISTRY[tool["name"][6:]][0].EXAMPLES[at.REGISTRY[tool["name"][6:]][1]]
            self.assertTrue(m._call(None,tool,args)["isError"])
            self.assertTrue(m._call(dict(self.c,privacy="sealed"),tool,args)["isError"])
            self.assertTrue(m._call(self.c,tool,dict(args,path="/sample"))["isError"])
            self.assertTrue(m._call(self.c,tool,dict(args,limit=True))["isError"])
        self.assertEqual(at.run("social_inventory",{"limit":1},self.c)["next_offset"],1)

    def test_timeline(self):
        def run(n,**kw):return sm.run(n,sm.EXAMPLES[n]|kw,self.posts,self.c)
        self.assertEqual(run("metadata")[0]["at"],"2026-02-01T17:00:00Z")
        self.assertEqual(run("snapshot_conflicts")[0]["changed"],["text"])
        self.assertEqual(run("metric_changes")[0]["changes"],{"likes":11})
        self.assertEqual(run("time_anomalies")[0]["key"],"p4")
        self.assertEqual(run("capture_history")[1]["key"],"p3")
        self.assertEqual(run("payment_window")[0]["days_from_post"],2)
        self.assertEqual(run("event_window",days=1)[0]["id"],"S2")
        self.assertEqual(run("edition_change")[0]["occurrence_change"],1)
        self.assertEqual(run("document_phrase")[0]["first_pages"],[2])
        self.assertEqual(run("traceline")[0]["edge_id"],"L1")
        self.assertTrue(run("claim_citations")[0]["exact_quote_in_post"])
        self.assertEqual(run("phrase_bursts",hours=2)[0]["distinct_ids"],3)
        self.assertEqual(run("crosspost_delays")[0]["seconds_from_anchor"],600)
        self.assertEqual(run("evidence_links")[0]["first_ids"],["S3"])
        self.assertEqual(sum(r["captures"] for r in run("coverage")),4)

    def test_export(self):
        report=dispatch.render_html(self.c)
        self.assertIn('href="#social-0"',report)
        self.assertNotIn("<script>alert(0)</script>",report)
        self.assertIn("&lt;script&gt;",report)
        with self.assertRaises(PermissionError):dispatch.render_html(dict(self.c,privacy="sealed"))

    def test_packets(self):
        for sid,term,payload in [
            ("R122","test:1",{"posts":[dict(no=1,resto=0,time=1,com="Example"),dict(no=2,resto=1,time=2,name="Ignored",com="&gt;&gt;1")] }),
            ("R123","12",[dict(created_at=WHEN,content="<p>Example</p>"),dict(created_at="2026-02-03T11:00:00Z",content="updated")]),
            ("R124",URI,dict(thread=dict(post=dict(uri=URI,author=dict(handle="example.test"),record=dict(createdAt=WHEN,text="Example")))))]:
            spec=collector.build(sid,term)
            with self.subTest(sid=sid),tempfile.TemporaryDirectory() as d,patch.object(evidence_packet,"guard",return_value=True):
                op=FakeOp(json.dumps(payload).encode())
                packet=collector.collect(spec,op=op)
                self.assertEqual(len(op.requests),1)
                path=Path(d)/"example.blumeevidence"
                collector.save_packet(packet,path)
                source=evidence_packet.as_source(path,"S5","Example","Sample")
                self.assertEqual(source["file_sha256"],packet["file_sha256"])
                posts=si.extract(dict(sources=[source]))
                self.assertTrue(posts[0]["key"].startswith("S5:"))
                if sid=="R122":
                    self.assertFalse(posts[1]["author"])
                    self.assertEqual(posts[1]["refs"],[posts[0]["key"]])
                    self.assertIn("If-modified-since",op.requests[0].headers)
                if sid=="R123":self.assertEqual(posts[1]["edit_of"],posts[0]["key"])
                with self.assertRaises(ValueError):
                    evidence_packet.load_bytes(json.dumps(dict(packet,requested_url=packet["requested_url"]+"/bad")).encode())
            for bad in ("", "../", "https://example.org/","a:123?test=2"):
                with self.assertRaises(collector.CollectionError):collector.build(sid,bad)
            with self.assertRaises(collector.CollectionError):collector.build(sid,term,page=2)

    def test_import_formats(self):
        x=dict(data=[dict(id="23",created_at=WHEN,text="hello",edit_history_tweet_ids=["22","23"],referenced_tweets=[dict(type="quoted",id="14")])])
        youtube=dict(items=[dict(id="abc",snippet=dict(videoId="123",publishedAt=WHEN,textDisplay="<b>sample</b>"))])
        reddit=dict(kind="Listing",data=dict(children=[dict(kind="t1",data=dict(name="t1_a",body="sample",link_id="t3_x",parent_id="t3_x",created_utc=1234567,permalink="/example"))]))
        for fmt,data,k,v in (("x",x,"edit_of","x:22"),("youtube",youtube,"text","sample"),("reddit",reddit,"reply_to","reddit:t3_x")):
            self.assertEqual(si.convert(json.dumps(data).encode(),fmt)[0][k],v)
        for platform in ("instagram","facebook","tiktok","threads","public-forum"):
            line=f"key,platform,post_id,at,text\nex,{platform},1,{WHEN},Hello"
            self.assertEqual(si.convert(line.encode(),"csv")[0]["platform"],platform)
        for bad in (dict(visibility="private"),dict(key="../secret"),dict(at="2001-01-01"),
                    dict(links=["https://host.example/?token=fake"]),dict(media=["invalid"]),dict(metrics={"likes":True})):
            with self.assertRaises(ValueError):si.convert(si.encode([samples()[0]|bad]).encode(),"json")
        with self.assertRaises(ValueError):si.convert(si.encode(samples()*2).encode(),"json")
        with self.assertRaises(ValueError):si.extract(dict(sources=self.c["sources"]*2))

    def test_operator(self):
        case=engine.new_case("Synthetic","What changed?")
        with tempfile.TemporaryDirectory() as d,patch.object(blume,"guard"),patch.object(blume,"say"),patch.object(blume,"yn",return_value=True):
            path=Path(d)/"sample.csv";path.write_text("key,platform,post_id,at,text\nex,forum,1,"+WHEN+",Hello")
            with patch.object(blume,"data_file",return_value=path),patch.object(blume,"ask",side_effect=["csv","","","Test","Sample","Example",""]):
                result=engine.apply(case,blume.append_social(case))
            self.assertEqual(si.extract(result)[0]["key"],"ex")
            self.assertEqual(result["sources"][0]["file_sha256"],engine.digest(path.read_bytes()))
if __name__=="__main__":unittest.main(verbosity=2)
