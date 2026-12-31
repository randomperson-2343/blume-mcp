"""Offline synthetic checks for public forum imports."""
import json
import unittest
from forum_import import packet_rows
from social_routes import _EXAMPLE,_HN,_FIREBASE,_BSKY

def parse(url,data):
    return packet_rows("R131" if url.startswith(_BSKY) else "R130",url,json.dumps(data).encode(),"2026-01-01T00:00:00Z","A")

class Forum(unittest.TestCase):
    def test_nested(self):
        doc=dict(id=12,time=100,title="Story",children=[dict(id=15,time=110,parent_id=12,text="<p>Reply &amp; text</p>")])
        a,b=parse(_HN+"items/12",doc)
        self.assertEqual(a["key"],b["reply_to"])
        self.assertEqual(a["thread"],b["thread"])
        self.assertEqual(b["text"],"Reply & text")
        with self.assertRaises(ValueError): parse(_HN+"items/1",doc)
    def test_item(self):
        a=parse(_FIREBASE+"2.json",dict(id=2,time=1,by="Example",text="Body"))[0]
        self.assertTrue(a["at"].startswith("1970-01-01T00:00:01"))
    def test_search(self):
        u=_HN+"search_by_date"
        self.assertFalse(parse(u,{"hits":[]}))
        self.assertEqual(parse(u,dict(hits=[dict(objectID="4",created_at="2026-01-01T00:00:01Z",story_id=6,comment_text="Hello")]))[0]["text"],"Hello")
        with self.assertRaises(ValueError): parse("https://example.org/api/v1/search_by_date",{"hits":[]})
    def test_bsky(self):
        d=dict(posts=[dict(uri=_EXAMPLE,author=dict(handle="example.test"),record=dict(text="Hello",createdAt="2025-01-01T00:00:00Z"))])
        for path in ("getPosts?uris="+_EXAMPLE,"searchPosts","getQuotes?uri="+_EXAMPLE):
            self.assertEqual(parse(_BSKY+path,d)[0]["text"],"Hello")
        with self.assertRaises(ValueError): parse(_BSKY+"getPosts?uris=other",d)
    def test_meta(self):
        from forum_import import meta_rows
        for fmt,text in (("facebook","message"),("instagram","caption")):
            d={"id":"22",text:"Sample",("created_time" if fmt=="facebook" else "timestamp"):"2025-12-01T00:00:00+0000"}
            self.assertEqual(meta_rows(json.dumps({"data":[d]}).encode(),fmt)[0]["text"],"Sample")
            d["privacy"]={"value":"FRIENDS"}
            with self.assertRaises(ValueError): meta_rows(json.dumps([d]).encode(),fmt)
if __name__=="__main__": unittest.main()
