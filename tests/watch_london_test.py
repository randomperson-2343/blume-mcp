"""Offline JamCam tests use synthetic catalog metadata. No footage or network."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_london as w

BASE = "https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/"


def station(number, name="Westminster Bridge", available="true"):
    ident = f"00002.{number:05d}"
    return {"id": "JamCams_" + ident, "placeType": "JamCam", "commonName": name,
            "additionalProperties": [{"key": "available", "value": available},
                                     {"key": "videoUrl", "value": BASE + ident + ".mp4"}]}


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc).astimezone(tz)


NOW = Clock.now(timezone.utc)


@patch.object(w, "datetime", Clock)
class LondonTest(unittest.TestCase):
    def read(self, stations, query="jamcam Westminster Bridge", modified=NOW):
        self.get = Mock(return_value=json.dumps(stations).encode())
        self.get.clip.return_value = modified
        rows = w.fetch("local", query, self.get)
        self.get.assert_called_once_with("https://api.tfl.gov.uk/Place/Type/JamCam")
        self.assertLessEqual(self.get.clip.call_count, 2)
        return rows

    def test_catalog_filtered_locally_and_bounded(self):
        records = [station(1, available="false"), station(7), station(4), station(3), station(3),
                   station(2, name="A406 north")]
        rows = self.read(records, "JamCam wEsTminster BRIDGE")
        self.assertEqual([r["id"] for r in rows], ["tfl:JamCams_00002.00003", "tfl:JamCams_00002.00004"])
        self.assertEqual([call.args[0] for call in self.get.clip.call_args_list], [r["url"] for r in rows])
        self.assertTrue(all(r["source"] == "Powered by TfL Open Data" and r["grade"] == "official" for r in rows))
        self.assertTrue(all(r["date"] == NOW.isoformat() for r in rows))
        self.assertEqual(rows, self.read(records[::-1]))
        row, = self.read(records, "jamcam A406")
        self.assertEqual(row["url"], BASE + "00002.00002.mp4")
        self.assertEqual(self.read(records, "jamcam Other Rd"), [])
        self.get.clip.assert_not_called()

    def test_recent_stale_and_no_timestamp_text_churn(self):
        at_limit = NOW - timedelta(minutes=15)
        recent, = self.read([station(3)], modified=at_limit)
        self.assertEqual(recent["date"], at_limit.isoformat())
        self.assertIn("Recent clip", recent["summary"])
        self.assertIn("No footage analyzed or stored", recent["summary"])
        newer, = self.read([station(3)], modified=at_limit + timedelta(seconds=1))
        self.assertEqual(recent["summary"], newer["summary"])
        self.assertNotEqual(recent["date"], newer["date"])
        stale, = self.read([station(3)], modified=at_limit - timedelta(seconds=1))
        self.assertIn("Stale clip", stale["summary"])
        self.assertEqual(stale["id"], recent["id"])

    def test_missing_future_and_unavailable(self):
        for stamp in (None, Clock(2025, 1, 1), Clock(2027, 1, 1, tzinfo=timezone.utc)):
            row, = self.read([station(1)], modified=stamp)
            self.assertIn("unverified", row["summary"])
            self.assertEqual(row["date"], "")
        row, = self.read([station(1, available="false")])
        self.get.clip.assert_not_called()
        self.assertIn("unavailable", row["summary"])
        self.assertEqual(row["date"], "")

    def test_malformed_feed_and_mismatched_links(self):
        for value in (BASE + "00002.00009.mp4", BASE + "00002.00001.mp4?x=1", BASE + "00002.00001.jpg",
                      "http://localhost/camera.mp4", "https://example.org/cam", BASE + "../00002.00001.mp4"):
            bad = station(1)
            bad["additionalProperties"][1]["value"] = value
            self.assertEqual(self.read([bad, station(2, "London Road")]), [])
            self.get.clip.assert_not_called()
        for payload in ([], {}, [dict(station(1), id="JamCams_00002X00001")],
                        [dict(station(1), commonName="bad\nname")], [station(1),station(1, available="false")]):
            with self.assertRaises(ValueError):
                self.read(payload)
            self.get.clip.assert_not_called()

    def test_bad_queries_blocked_before_request(self):
        get = Mock()
        for q in ("jamcam", "jamcam  ", "jamcam https://example.org", "jamcam ../road", "jamcam a\nb",
                  "A406", "jamcam ab?query", "jamcam " + "a" * 114, None):
            with self.assertRaises(ValueError):
                w.fetch("local", q, get)
        with self.assertRaises(ValueError):
            w.fetch("world", "jamcam A406", get)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
