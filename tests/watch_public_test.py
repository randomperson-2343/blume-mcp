"""Offline checks for Watch feeds. All records and identifiers below are synthetic."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_public as w


def rss(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


def post(title, token="story", publisher="Example News", link="", stamp="Thu, 01 Jan 2026 11:05:00 -0500"):
    link = link or "https://news.google.com/rss/articles/" + token + "?oc=5"
    return (f"<item><title>{escape(title)} - {escape(publisher)}</title>"
            f"<source>{escape(publisher)}</source><link>{escape(link)}</link>"
            f"<pubDate>{stamp}</pubDate><description>Not part of the headline</description></item>")


def weather(**override):
    values = dict(status="Actual", id="urn:oid:2.49.1.abc.2.0", headline="Flood Warning",
                  areaDesc="Example County", severity="Severe", sent="2026-03-01T14:10:31-05:00",
                  expires="2026-03-01T17:00:00-05:00")
    return {"properties":dict(values, **override)}


def nws(*items):
    return json.dumps({"type":"FeatureCollection", "features":items}).encode()


def kev(*items):
    return json.dumps({"count":len(items),"vulnerabilities":items}).encode()


class WatchPublicTests(unittest.TestCase):
    def read(self, category, topic, data):
        get = Mock(return_value=data)
        rows = w.fetch(category, topic, get)
        self.assertEqual(get.call_count, 1)
        self.url = urlsplit(get.call_args.args[0])
        self.assertIn(self.url.hostname, w.HOSTS)
        self.assertEqual(self.url.scheme, "https")
        self.assertLessEqual(len(rows), 100)
        self.assertEqual(len(rows), len({row["id"] for row in rows}))
        limits = {"id":300,"url":2048,"title":300,"source":160,"grade":12,"summary":1800,"date":40}
        for row in rows:
            self.assertEqual(set(row), set(limits))
            for key, limit in limits.items():
                self.assertTrue(row[key].isprintable() and 0 < len(row[key]) <= limit, key)
        return rows

    def test_input_rejected_before_network(self):
        get = Mock()
        for category,query in [("world","https://example.org"),("local","12345"),("cyber","site:example.org"),
                               ("local","ZZC123"),("world","secret@example.org"),("world","X\nHeader"),
                               ("world","A"*121),("world",""),("world",None),("other","news")]:
            with self.assertRaises(ValueError):
                w.fetch(category,query,get)
        get.assert_not_called()

    def test_world_search_encoding_and_headline_match(self):
        result = self.read("world", "Trade & tariffs", rss(post("Trade tariff rules"),
                           post("Trade only", "two"), post("Sale", "three", publisher="Trade tariffs")))
        self.assertEqual(result[0]["title"], "Trade tariff rules")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["date"], "2026-01-01T16:05:00+00:00")
        self.assertEqual(result[0]["grade"], "reported")
        self.assertEqual(self.url.hostname, "news.google.com")
        self.assertEqual(parse_qs(self.url.query)["q"], ["Trade & tariffs when:7d"])

    def test_incident_search(self):
        data = rss(post("Hospital reports ransomware"), post("Hospital opens facility", "two"),
                   post("Retail chain reports data breach", "three"))
        self.assertEqual(len(self.read("cyber","all",data)), 2)
        row, = self.read("cyber","hospitals",data)
        self.assertEqual(row["grade"], "reported")
        self.assertIn("ransomware", row["title"])

    def test_local_town_filters(self):
        data = rss(post("Exampleville schools close"), post("Fictiontown schools close", "two"),
                   post("Exampleville obituary", "three"), post("Storm", "four", "Exampleville Herald"))
        row, = self.read("local","Exampleville CA",data)
        self.assertEqual(row["title"], "Exampleville schools close")
        self.assertIn("Exampleville CA", parse_qs(self.url.query)["q"][0])

    def test_rows_capped_and_stable(self):
        body = rss(*(post("Trade deal", str(i)) for i in range(120)), post("Trade deal", "1"))
        self.assertEqual(len(self.read("world","trade",body)),100)
        base = self.read("world","trade",rss(post("Trade deal"), post("Trade deal")))
        self.assertEqual(len(base), 1)
        changed = self.read("world","trade",rss(post("Trade deal updated")))
        self.assertEqual(base[0]["id"], changed[0]["id"])

    def test_untrusted_markup_and_links(self):
        for data in (b"<html/>", b"garbage", b"<!DOCTYPE rss><rss><channel/></rss>",
                     rss(post("Topic", link="https://news.google.com.example.org/rss/articles/id")),
                     rss(post("Topic", link="http://127.0.0.1")), rss(post("Topic",stamp="unknown"))):
            with self.assertRaises(ValueError):
                w.fetch("world","Topic",lambda *_:data)
        self.assertEqual(self.read("world","topic",rss()), [])

    def test_nws_alerts(self):
        data = nws(weather(), weather(status="Test"), weather(messageType="Cancel"))
        row, = self.read("local","cac001",data)
        self.assertEqual((self.url.hostname,self.url.query), ("api.weather.gov","zone=CAC001"))
        self.assertEqual(row["date"], "2026-03-01T19:10:31+00:00")
        self.assertIn("Expires 2026-03-01T22:00:00+00:00", row["summary"])
        self.assertEqual(row["grade"], "official")
        self.assertEqual(self.read("local","CA",nws()), [])
        self.assertEqual(self.url.query, "area=CA")
        self.assertEqual(self.read("local","MAZ012",nws()), [])
        self.assertEqual(self.url.query, "zone=MAZ012")
        for data in [nws(weather(id="bad")),nws(weather(sent="not a date")),b"{}"]:
            with self.assertRaises(ValueError):
                self.read("local","CA",data)

    def test_kev_is_an_advisory_not_a_confirmed_breach(self):
        first = dict(cveID="CVE-2025-0000", dateAdded="2026-01-01",
                     vendorProject="Example", product="Mail", vulnerabilityName="Mail security update")
        other = dict(first, cveID="CVE-2025-0100", vendorProject="Other", dateAdded="2026-01-02")
        rows = self.read("cyber","kev",kev(first,other))
        self.assertEqual(rows[0]["id"], other["cveID"])
        row, = self.read("cyber","KEV Example",kev(first,other))
        self.assertEqual(self.url.hostname,"raw.githubusercontent.com")
        self.assertNotIn("Example", self.url.geturl())
        self.assertEqual(row["date"], first["dateAdded"])
        self.assertIn("does not establish a breach",row["summary"])
        self.assertEqual(row["grade"],"official")
        for body in (b"{}",kev(),kev(dict(first,cveID="../link"))):
            with self.assertRaises(ValueError):
                self.read("cyber","kev",body)

    def test_network_failures_propagate(self):
        for category,query in (("cyber","kev"),("world","trade"),("local","CAC001")):
            with self.assertRaises(TimeoutError):
                w.fetch(category,query,Mock(side_effect=TimeoutError))


if __name__ == "__main__":
    unittest.main()
