"""Synthetic public catalog fixtures. No downloads, IP addresses or image content."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"toolkit/scripts"))
import watch_america as a


def bc(num=1, **kwargs):
    return {"id":num, "links":{"imageDisplay":f"/images/{num}.jpg?t=123"}, "name":"Test Road",
            "caption":"Near Junction City", "is_on":True, "should_appear":True, **kwargs}


def ca(district=4):
    return {"cctv":{"location":{"district":str(district),"nearbyPlace":"Bay City","locationName":"Main"},
                    "inService":"true", "recordTimestamp":{"recordEpoch":"1700000000"},
                    "imageData":{"static":{"currentImageURL":f"{a._CA}/d{district}/cctv/image/bay12/bay12.jpg"}}}}


class America(unittest.TestCase):
    def run_query(self, data, region="bc", term=""):
        get=Mock(return_value=json.dumps(data).encode())
        rows=a.fetch(region,term,get)
        get.assert_called_once()
        self.url=get.call_args.args[0]
        return rows

    def test_bc_attribution_and_freshness(self):
        now=datetime.now(timezone.utc)-timedelta(minutes=1)
        row=bc(last_update_modified=now.isoformat(),credit='Credit <a href="example">Agency</a>')
        out,=self.run_query([row],term="junction")
        self.assertEqual(self.url,a._BC+"/api/webcams/")
        self.assertIn("within 15 minutes",out["summary"])
        self.assertIn("Credit Agency",out["summary"])
        self.assertIn("Open Government Licence",out["source"])
        self.assertEqual(out["url"],a._BC+"/images/1.jpg")
        self.assertEqual(out["date"],now.isoformat())
        row["last_update_modified"]=(now-timedelta(days=1)).isoformat()
        self.assertIn("Stale",self.run_query([row])[0]["summary"])
        row["last_update_modified"]=(now+timedelta(days=1)).isoformat()
        self.assertEqual(self.run_query([row])[0]["date"],"")

    def test_reject_untrusted_links(self):
        for url in ("https://example.org/1.jpg","/images/3.jpg","/images/1.jpg?token=123","//other/1.jpg"):
            row=bc()
            row["links"]["imageDisplay"]=url
            self.assertRaises(ValueError,self.run_query,[row])
        for url in ("https://example.org/1.jpg",a._CA+"/d7/cctv/image/x/x.jpg",a._CA+"/d4/cctv/image/../file.jpg"):
            row=ca()
            row["cctv"]["imageData"]["static"]["currentImageURL"]=url
            self.assertRaises(ValueError,self.run_query,{"data":[row]},"ca")

    def test_filter_and_bound(self):
        rows=[bc(i) for i in range(1,22)]
        self.assertEqual(len(self.run_query(rows)),8)
        self.assertEqual(self.run_query(rows),self.run_query(rows[::-1]))
        self.assertEqual(self.run_query(rows,term="unrelated"),[])
        rows[0]["should_appear"]=False
        self.assertEqual(self.run_query(rows[:2]),self.run_query(rows[1:2]))
        rows[1]["is_on"]=False
        self.assertIn("offline",self.run_query(rows[:2])[0]["summary"])

    def test_ca_no_image_time_or_path_injection(self):
        for n in (1,4,7,12):
            result,=self.run_query({"data":[ca(n)]},"ca",f"d{n} bay city")
            self.assertEqual(self.url,a._CA+f"/d{n}/cctv/cctvStatusD{n:02}.json")
            self.assertEqual(result["date"],"")
            self.assertIn("age unknown",result["summary"])
        self.run_query({"data":[ca()]},"ca","Main")
        self.assertEqual(self.url,a._CA+"/d4/cctv/cctvStatusD04.json")
        for term in ("d13","d0","https://example.com", "../path"):
            get=Mock()
            self.assertRaises(ValueError,a.fetch,"ca",term,get)
            get.assert_not_called()


if __name__=="__main__":
    unittest.main()
