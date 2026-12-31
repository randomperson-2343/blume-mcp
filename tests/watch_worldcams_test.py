"""Offline safety and routing tests. All search fixtures are synthetic."""
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
import json
import tempfile
import unittest
from unittest.mock import Mock,patch
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"toolkit/scripts"))
import watch as w
import watch_worldcams as cams


def place(**kw):
    sample={"name":"Exampleville","country":"Example","country_code":"XX",
            "latitude":41.236432,"longitude":-99.8545}
    return json.dumps({"results":[dict(sample,**kw)]}).encode()


def rows(*urls):
    return json.dumps({"results":{"bindings":[{"place":{"value":"http://www.wikidata.org/entity/Q42"},
           "page":{"value":link}} for link in urls]}}).encode()


class Cameras(unittest.TestCase):
    def test_city_and_country(self):
        url="https://example.org/webcam"
        get=Mock(side_effect=[place(),rows(url,url)])
        item,=cams.fetch("cameras","Exampleville, xx",get)
        self.assertEqual(item["url"],url)
        self.assertEqual(w.record(item)["grade"],"unverified")
        self.assertEqual(item["date"],"")
        self.assertEqual(get.call_count,2)
        first,second=[urlsplit(c.args[0]) for c in get.call_args_list]
        self.assertEqual({first.netloc,second.netloc},cams.HOSTS)
        self.assertEqual(parse_qs(first.query)["countryCode"],["XX"])
        q=parse_qs(second.query)["query"][0]
        self.assertIn("Point(-99.85 41.24)",q)
        self.assertNotIn("Exampleville",q)
        self.assertNotIn("41.236432",q)

    def test_only_show_public_links(self):
        unsafe=("http://example.org/x","https://127.0.0.1/test","https://localhost/",
                "https://x.example.org:1000/","https://user:secret@example.org",
                "https://x.local/a","https://example.org/file?secret=x",
                "https://example.org/%0A","https://example.org/login")
        get=Mock(side_effect=[place(),rows(*unsafe)])
        item,=cams.fetch("cameras","Exampleville",get)
        self.assertIn("map link only",item["summary"])
        self.assertEqual(item["grade"],"unverified")
        self.assertEqual(get.call_count,2)

    def test_invalid_and_unknown(self):
        for term in ("", "feed bad","feed london","feed hk https://example.org","1 Main Street","0,0",
                     "www.example.org","City, Z", "private@example.org","City, US, CA","City\nTown"):
            with self.subTest(term=term), self.assertRaises(ValueError):
                cams.validate("cameras",term)
        with self.assertRaises(w.WatchError):
            cams.fetch("cameras","Unknown",Mock(return_value=b"{}"))
        with self.assertRaises(ValueError):
            cams.fetch("cameras","Exampleville, ZZ",Mock(return_value=place()))
        with self.assertRaises(ValueError):
            cams.fetch("cameras","Exampleville",Mock(return_value=place(latitude=150)))

    def test_feeds_use_dedicated_hosts(self):
        for region in cams.FEEDS:
            q="feed "+region+" Example"
            source=cams.provider(q)
            get=Mock()
            with patch.object(source,"fetch",return_value=[]) as run:
                self.assertEqual(cams.fetch("cameras",q,get),[])
                run.assert_called_once()
            get.assert_not_called()
            self.assertFalse(source.HOSTS & cams.HOSTS)

    def test_update_only_on_status_change(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(Path,"home",return_value=Path(tmp)):
            db=w.store()
            self.addCleanup(db.close)
            with db:w.put(db,"permission",w.VERSION)
            idx=w.add(db,"cameras","feed sg",60)
            r=dict(id="cam:sg:0001",title="Sample",date="2025-01-01",grade="official",
                   summary="Recent",source="Example",url="https://example.org/1.jpg")
            refreshed=dict(r,date="2025-01-02",url="https://example.org/2.jpg")
            stale=dict(refreshed,summary="Stale")
            with patch.object(cams.provider("feed sg"),"fetch",side_effect=[[r],[refreshed],[stale]]):
                self.assertEqual([w.check(db,idx,force=True) for _ in range(3)],[0,0,1])
            result,=w.items(db,topic=idx,unread=True)
            self.assertEqual(result["url"],refreshed["url"])
            self.assertEqual(w.compare(db,result["number"])["parallels"],[])

    def test_town_instructions_are_generic(self):
        # No personal locations in the default hints, the guide or the tests.
        self.assertEqual(w.adapter("local").HINTS["local"],
                         "Town name for news, or US state or county code for weather alerts")
        docs=Path(__file__).resolve().parents[1]/"docs/watch.md"
        self.assertIn("| Local | A town name for news or a two-letter US state code for weather alerts |",docs.read_text())

if __name__=="__main__":
    unittest.main()
