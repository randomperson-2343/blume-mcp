"""Exercise the social acquisition boundary offline with synthetic responses."""
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import blume_mcp as m
import collector as c
import evidence_packet as ep
import social_routes as social


def response(spec):
    sid=spec["adapter"]
    if sid in ("R130","R130-comments"):
        return {"hits":[{"objectID":"1","title":"Example","created_at_i":1000,
                         "comment_text":"Example","author":"example"}],"page":spec["page"]-1}
    if sid=="R130-item":
        return {"id":1,"type":"story","title":"Example","by":"example","time":1000,"kids":[2]}
    if sid=="R130-thread":
        return {"id":1,"type":"story","title":"Example","author":"example","created_at_i":1000,"children":[]}
    post={"uri":social._EXAMPLE,"record":{"text":"Example","createdAt":"2025-01-01T00:00:00Z"},
          "author":{"handle":"example.test","did":"did:plc:"+"a"*24}}
    return {"posts":[post],"uri":social._EXAMPLE} if sid=="R131-quotes" else {"posts":[post]}


class TestSocialRoutes(unittest.TestCase):
    def test_routes_to_saved_packets(self):
        tools=social.definitions(m._tool)
        self.assertEqual(len(set(x["name"] for x in tools)),7)
        for t in tools:
            with self.subTest(tool=t["name"]):
                field=t["inputSchema"]["required"][0]
                arg={field:{"item_id":1,"query":"example","post_uri":social._EXAMPLE}[field]}
                self.assertTrue(m._valid(t["inputSchema"],arg))
                self.assertFalse(m._valid(t["inputSchema"],dict(arg,token="no")))
                plan,=social.inputs(t["name"],arg)
                sid=plan["resource"]
                spec=c.build(sid,plan["term"],plan["page"])
                self.assertEqual(spec["method"],"GET")
                self.assertFalse(spec.get("auth"))
                raw=json.dumps(response(spec)).encode()
                headers={"Content-Type":"application/json","ETag":"","Last-Modified":"","Date":""}
                with patch.object(c,"request",return_value=(raw,headers)) as req:
                    packet=c.collect(spec,op=object())
                    req.assert_called_once()
                with tempfile.TemporaryDirectory() as d:
                    f=Path(d)/"test.blumeevidence"
                    c.save_packet(packet,f)
                    self.assertEqual(ep.load_bytes(f.read_bytes()),(packet,raw))
                    with patch.object(ep,"guard",return_value=True):
                        source=ep.as_source(f,"S1","Demo","Demo")
                    self.assertEqual(source["kind"],"public social records")
                    self.assertEqual(len(json.loads(source["text"])["posts"]),1)
                    with self.assertRaises(ValueError):
                        ep.load_bytes(json.dumps(dict(packet,requested_url=packet["requested_url"]+"?bad=1")).encode())

    def test_bounds(self):
        for sid,route in social.routes(c).items():
            with self.subTest(sid=sid):
                for term in ("", "a\nb", "a"*161):
                    with self.assertRaises(c.CollectionError):route["build"](term,1)
                if sid in ("R130","R130-comments"):
                    spec=route["build"]("foo&tags=bad",3)
                    q=parse_qs(urlsplit(spec["url"]).query)
                    self.assertEqual(q["page"],["2"])
                    self.assertEqual(q["query"],["foo&tags=bad"])
                    self.assertEqual(q["tags"],["story" if sid=="R130" else "comment"])
                else:
                    with self.assertRaises(c.CollectionError):route["build"](route["example"],2)
                    if sid != "R131":
                        with self.assertRaises(c.CollectionError):route["build"]("https://example.org",1)

    def test_unrelated_records_are_rejected(self):
        for sid,route in social.routes(c).items():
            with self.subTest(sid=sid):
                spec=route["build"](route["example"],1)
                spec.update(adapter=sid,page=1)
                data=response(spec)
                social.validate(spec,json.dumps(data).encode())
                if sid in ("R130","R130-comments"):data["page"]=3
                elif sid.startswith("R130"):data["id"]=2
                elif sid=="R131-post":data["posts"][0]["uri"]+="1"
                elif sid=="R131-quotes":data["uri"]+="1"
                else:data["posts"]="error"
                with self.assertRaises(ValueError):social.validate(spec,json.dumps(data).encode())

if __name__=="__main__":unittest.main(verbosity=2)
