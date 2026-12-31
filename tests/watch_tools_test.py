"""End-to-end offline Watch RPC tests with synthetic public records."""
from datetime import datetime, timezone, timedelta
from email.message import Message
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"toolkit/scripts"))
import watch as w
import public_mcp as mcp
import watch_tools as tools


class WatchTools(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mock in [patch.object(Path,"home",return_value=Path(tmp.name)),
                     patch("socket.socket",side_effect=AssertionError("Unexpected network"))]:
            mock.start()
            self.addCleanup(mock.stop)
        self.db=db=w.store()
        self.addCleanup(db.close)
        with db:
            w.put(db,"permission",w.VERSION)
            w.put(db,"contact","Private Sentinel sentinel@example.org")
        self.idx=w.add(db,"history","hidden query",30)
        self.other=w.add(db,"world","private monitor",60)
        a=dict(id="a",title="Foreign export controls on industrial chips",source="Official",
               summary="Restrictions on overseas distribution",grade="official",date="2026-02-10",url="https://example.org/a")
        b=dict(a,id="b",date="2008-01-01",title="Foreign export controls on advanced processors",url="https://example.org/b")
        c=dict(a,id="c",date="2011-05-01",title="Foreign export controls secret",url="https://example.org/secret")
        with patch.object(w.adapter("history"),"fetch",return_value=[b,a]), \
             patch.object(w.adapter("world"),"fetch",return_value=[c]):
            for idx in [self.idx,self.other]:
                w.check(db,idx)
        self.num=w.items(db,topic=self.idx)[0]["number"]

    def call(self,name="digest",profile="bionic",**args):
        state={"ready":True,"initialized":True,"watch_profile":profile,"session":mcp.workspace.empty_case()}
        request={"jsonrpc":"2.0","id":123,"method":"tools/call","params":{"name":"blume_watch_"+name,"arguments":args}}
        r=mcp.reply(request,state)
        text=json.dumps(r)
        for hidden in ("sentinel","hidden query","secret","private monitor"):
            self.assertNotIn(hidden,text.lower())
        if "error" in r:
            return r["error"]["code"]
        self.assertFalse(r["result"]["isError"])
        return json.loads(r["result"]["content"][0]["text"])

    def test_explicit_scoping_and_revoke(self):
        self.assertNotIn("records",self.call())
        w.edit(self.db,self.idx,"share","bionic")
        w.edit(self.db,self.other,"share","pi")
        for profile in ("",None,"unknown","lmstudio","manual"):
            self.assertNotIn("records",self.call(profile=profile))
        self.assertEqual(len(self.call()["records"]),2)
        self.assertEqual(len(self.call(limit=1)["records"]),1)
        self.assertEqual(self.call(unread=True)["records"],[])
        self.assertEqual(self.call(topic=self.other)["records"],[])
        self.assertEqual(len(self.call("parallels",number=self.num)["parallels"]),1)
        n=w.items(self.db,topic=self.other)[0]["number"]
        self.assertNotIn("current",self.call("parallels",number=n))
        w.edit(self.db,self.idx,"pause")
        self.assertNotIn("records",self.call())
        w.edit(self.db,self.idx,"resume")
        self.assertNotIn("records",self.call())
        w.edit(self.db,self.idx,"share","bionic")
        w.stop(self.db)
        self.assertNotIn("records",self.call())
        self.assertNotIn("parallels",self.call("parallels",number=self.num))

    def test_reject_extra_fields_and_wrong_types(self):
        for args in (dict(path="/me"),dict(watch_profile="pi"),dict(url="https://example.org"),
                     dict(limit=True),dict(limit=11),dict(topic=0),dict(unread=1)):
            self.assertEqual(self.call(**args),-32602)
        for args in ({},{"number":False},{"number":"1"},{"number":-1},{"number":1,"start":True}):
            self.assertEqual(self.call("parallels",**args),-32602)
        for t in tools.TOOLS:
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertFalse(t["annotations"]["openWorldHint"])

    def test_no_folder_created_by_implicit_queries(self):
        with tempfile.TemporaryDirectory() as root,patch.object(Path,"home",return_value=Path(root)):
            self.assertIn("status",self.call())
            self.assertFalse(list(Path(root).iterdir()))

    def test_tfl_header_only(self):
        provider=w.adapter("local","jamcam A406")
        url="https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/00002.00008.mp4"
        get=w.reader(self.db,provider,lambda:True)
        req=MagicMock()
        req.status=200
        req.url=url
        h=req.headers=Message()
        h["Content-Type"]="video/mp4"
        h["Content-Length"]="100"
        h["Last-Modified"]="Wed, 30 Dec 2026 19:00:00 GMT"
        with patch.object(w,"build_opener") as opener,patch("time.sleep"):
            opener.return_value.open.return_value.__enter__.return_value=req
            for bad in (url+"?fake",url.replace("jamcams","elsewhere"),url.replace("mp4","exe")):
                with self.assertRaises(w.WatchError):
                    get.clip(bad)
            with self.assertRaises(w.WatchError):
                get(url)
            self.assertEqual(get.clip(url).hour,19)
            self.assertEqual(opener.return_value.open.call_args.args[0].get_method(),"HEAD")
            del h["Last-Modified"]
            self.assertIsNone(get.clip(url))
            h.replace_header("Content-Type","text/html")
            self.assertIsNone(get.clip(url))
            req.read.assert_not_called()

    def test_clip_rotation_is_not_an_incident(self):
        idx=w.add(self.db,"local","jamcam A406",60)
        station={"id":"JamCams_00002.00008","placeType":"JamCam","commonName":"A406",
                 "additionalProperties":[{"key":"available","value":"true"},
                   {"key":"videoUrl","value":"https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/00002.00008.mp4"}]}
        now=datetime.now(timezone.utc)
        with patch.object(w,"public_get",return_value=json.dumps([station]).encode()),patch("time.sleep"), \
             patch.object(w,"clip_time",side_effect=[now-timedelta(minutes=3),now,now-timedelta(minutes=22),None]):
            self.assertEqual(w.check(self.db,idx,force=True),0)
            self.assertEqual(w.check(self.db,idx,force=True),0)
            self.assertEqual(w.items(self.db,topic=idx)[0]["date"],now.isoformat())
            self.assertEqual(w.check(self.db,idx,force=True),1)
            self.assertIn("Stale clip",w.items(self.db,topic=idx)[0]["summary"])
            self.assertEqual(w.check(self.db,idx,force=True),1)
            self.assertIn("unverified",w.items(self.db,topic=idx)[0]["summary"])


if __name__=="__main__":
    unittest.main()
