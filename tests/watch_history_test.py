"""Synthetic fixtures for Watch's archive searches and local historical comparisons."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_history as history


def fixture(**fields):
    return json.dumps(fields).encode()


def document(number, title, when="2001-03-04", summary=""):
    return {"title": title, "id": str(number), "date": when, "summary": summary,
            "source": "Test archive", "grade": "reported", "url": f"https://example.org/{number}"}


class IndexTests(unittest.TestCase):
    def request(self, get):
        get.assert_called_once()
        url = urlsplit(get.call_args.args[0])
        self.assertEqual(url.scheme, "https")
        self.assertIn(url.netloc, history.HOSTS)
        return url.netloc, parse_qs(url.query)

    def test_invalid_topics_send_nothing(self):
        get = Mock()
        for kind, value in [("foo", "Cuba"), ("history", "bills"), ("archives", "UK ."),
                            ("cia", "vpn://host"), ("cia", 'x" OR *:*'), ("cia", "a\nb"),
                            ("cia", "x" * 101), ("history", ""), ("archives", None)]:
            with self.subTest(kind=kind, value=value), self.assertRaises(ValueError):
                history.fetch(kind, value, get)
        get.assert_not_called()

    def test_cia_official_dedupes_and_ignores_foreign_links(self):
        get = Mock(return_value=b"""
            <a href="//other.org/readingroom/collection/id">Bad</a>
            <a href="/readingroom/collection/orion"><b>Orion &amp; Jade</b></a>
            <a href="/readingroom/collection/orion">Link</a>
            <a href="/readingroom/collection/more-documents">here</a>""")
        rows = history.fetch("cia", "featured", get)
        self.assertEqual(self.request(get)[0], "www.cia.gov")
        self.assertEqual([r["title"] for r in rows], ["Orion & Jade", "More Documents"])
        self.assertEqual(rows[0]["grade"], "official")
        self.assertEqual(rows[0]["date"], "")

    def test_cia_mirror_title_is_quoted_and_encoded(self):
        get = Mock(return_value=fixture(response={"docs": [
            {"identifier": "CIA-Test", "title": ["Orion & Jade"], "date": "1969-03-12T00:00:00Z"},
        ]}))
        row, = history.fetch("cia", "Orion & Jade", get)
        host, query = self.request(get)
        self.assertEqual(host, "archive.org")
        self.assertEqual(query["q"], ['collection:cia-collection AND title:"Orion & Jade"'])
        self.assertEqual(row["url"], "https://archive.org/details/CIA-Test")
        self.assertEqual((row["grade"], row["date"]), ("unverified", "1969-03-12"))

    def test_gwu_parses_excerpt_without_inventing_dates(self):
        get = Mock(return_value=b"""
            <div class="views-row"><h3><a href="/node/401"><span>Orion<br>Documents</span></a></h3>
            <div class="views-field views-field-search-api-excerpt"><span>November 1942
            <strong>documents</strong> about Orion.</span></div></div>""")
        row, = history.fetch("archives", "Orion", get)
        host, params = self.request(get)
        self.assertEqual(host, "nsarchive.gwu.edu")
        self.assertEqual(params["s"], ["Orion"])
        self.assertEqual(params["type[briefing_book]"], ["briefing_book"])
        self.assertEqual(row["url"], "https://nsarchive.gwu.edu/node/401")
        self.assertEqual(row["title"], "Orion Documents")
        self.assertIn("1942 documents", row["summary"])
        self.assertEqual((row["grade"], row["date"]), ("reported", ""))

    def test_empty_index_is_distinct_from_an_error_page(self):
        get = Mock(return_value=b'<span class="view-summary-highlight">0</span> results(s) found')
        self.assertEqual(history.fetch("archives", "Orion", get), [])
        get.return_value = b"<p>Unable to serve results</p>"
        for category, query in (("cia", "featured"), ("archives", "Orion")):
            with self.assertRaises(ValueError):
                history.fetch(category, query, get)

    def test_uk_defence_filter_and_citation(self):
        get = Mock(return_value=fixture(results=[{
            "title": "Operations", "description": "Report", "link": "/government/publications/ops",
            "public_timestamp": "2013-09-16T08:00:00Z"}]))
        row, = history.fetch("archives", "UK Iraq", get)
        host, params = self.request(get)
        self.assertEqual(host, "www.gov.uk")
        self.assertEqual(params["filter_format"], ["foi_release"])
        self.assertEqual(params["filter_organisations"], ["ministry-of-defence"])
        self.assertEqual(params["q"], ["Iraq"])
        self.assertEqual(row["date"], "2013-09-16")
        self.assertIn("FOI", row["source"])

    def test_bills_use_last_update_and_status(self):
        get = Mock(return_value=fixture(items=[
            {"billId": 44, "shortTitle": "River Bill", "isAct": True, "lastUpdate": "2019-02-12T19:05:00"},
            {"billId": 48, "shortTitle": "River Bill", "currentStage": {"description": "2nd reading"}},
        ]))
        act, bill = history.fetch("history", "bills river", get)
        self.assertEqual(self.request(get)[1]["SearchTerm"], ["river"])
        self.assertEqual(act["url"], "https://bills.parliament.uk/bills/44")
        self.assertEqual((act["summary"], act["date"]), ("Act", "2019-02-12"))
        self.assertEqual(bill["summary"], "2nd reading")

    def test_register_samples_new_and_old_and_dedupes(self):
        def notice(n, day):
            return dict(title="Application " + n, document_number=n, abstract="x" * 2000,
                        html_url="https://www.federalregister.gov/documents/" + n, publication_date=day)
        recent, old = notice("123", "2026-04-16"), notice("45", "2004-01-12")
        get = Mock(side_effect=[fixture(results=[recent, old]), fixture(results=[old])])
        rows = history.fetch("history", "import duties", get)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[1]["summary"]), 1800)
        first, second = [parse_qs(urlsplit(c.args[0]).query) for c in get.call_args_list]
        self.assertEqual(first["order"], ["newest"])
        self.assertIn("conditions[publication_date][lte]", second)
        self.assertEqual(second["conditions[term]"], ['"import duties"'])

    def test_malformed_responses_are_not_empty_results(self):
        for category, query, raw in [
            ("cia", "Orion", fixture(response={"docs": [{"identifier": "../evil", "title": "Foo"}]})),
            ("history", "Orion", fixture(results=[{"document_number": "124", "html_url": "https://fake.org"}])),
            ("history", "bills Orion", fixture(items={})),
            ("archives", "uk Orion", fixture(results=[{"link": "//fake.org"}])),
        ]:
            with self.subTest(category=category), self.assertRaises(ValueError):
                history.fetch(category, query, Mock(return_value=raw))


class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.current = document(1, "Steel import tariffs in Mexico", "2026-04-16T03:00:00Z")
        self.earlier = document(2, "Steel import tariffs in Canada", "1988-09-08")

    @patch("socket.socket", side_effect=AssertionError("No network"))
    def test_returns_citations_and_evidence(self, _network):
        match, = history.parallels(self.current, [self.earlier])
        self.assertEqual(match["url"], self.earlier["url"])
        self.assertEqual(match["date"], "1988-09-08")
        self.assertEqual(set(match["shared_terms"]), {"steel", "import", "tariffs"})
        self.assertEqual(match["differences"], {"current_only": ["mexico"], "earlier_only": ["canada"]})
        self.assertIn("Mexico", match["current_excerpt"])
        self.assertIn("Canada", match["earlier_excerpt"])
        self.assertIn("causation", match["limit"])
        self.assertTrue(0 < match["score"] < 1)
        json.dumps(match)

    def test_excludes_undated_future_duplicates_and_unrelated_results(self):
        candidates = [
            dict(self.earlier, date=when) for when in ("", "2004-02-31", "2026-04-16", "2030-01-02")
        ] + [dict(self.earlier, id="1"), dict(self.earlier, url=self.current["url"]),
             dict(self.earlier, title=self.current["title"]), dict(self.earlier, url="file:///tmp/x"),
             document(9, "Steel railroad bridge"), document(10, "Arctic shipping routes")]
        self.assertEqual(history.parallels(self.current, candidates), [])
        self.assertEqual(history.parallels(dict(self.current, date=""), [self.earlier]), [])

    def test_boilerplate_does_not_anchor_comparisons(self):
        a = document(8, "Federal Register Notice of Proposed Rule for Motor Vehicles", "2025-03-07")
        b = document(9, "Federal Register Notice of Proposed Rule for Medical Devices")
        self.assertEqual(history.parallels(a, [b]), [])

    def test_local_matches_are_ranked_bounded_and_repeatable(self):
        earlier = [document(4, "Import tariffs in Europe"), self.earlier, self.earlier,
                   document(3, "Steel tariffs in Japan")]
        matches = history.parallels(self.current, earlier, limit=2)
        self.assertEqual(matches, history.parallels(self.current, reversed(earlier), limit=2))
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0]["url"], self.earlier["url"])
        self.assertNotEqual(matches[0]["url"], matches[1]["url"])
        self.assertEqual(history.parallels(self.current, earlier, limit=0), [])

    def test_older_analogues_not_crowded_out_by_recent_headlines(self):
        recent = [document(n, "Steel import tariffs in Mexico amended " + place, "2026-02-01")
                  for n, place in enumerate(["Texas", "Ohio", "Wisconsin"], start=3)]
        rows = history.parallels(self.current, recent + [self.earlier])
        self.assertIn("1988-09-08", {r["date"] for r in rows})


if __name__ == "__main__":
    unittest.main()
