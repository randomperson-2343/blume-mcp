"""Synthetic Finnish station records. No network, disk state or images."""
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_europe as eu

CATALOG = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
NOW = datetime(2026, 6, 1, 10, 30, tzinfo=timezone.utc)


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz)


def station(i, **changes):
    key = f"C{i:05d}"
    props = dict(id=key, name="vt4_Jyväskylä", state=None, collectionStatus="GATHERING",
                 presets=[{"id": key + "02", "inCollection": True},
                          {"id": key + "01", "inCollection": True}])
    props.update(changes)
    return {"id": key, "properties": props}


def measurements(i, minutes=5):
    key = f"C{i:05d}"
    value = NOW - timedelta(minutes=minutes)
    return {"id": key, "presets": [{"id": key + "01", "measuredTime": value.isoformat()}]}


@patch.object(eu, "datetime", Clock)
class EuropeTests(unittest.TestCase):
    def read(self, stations, times, term=""):
        a = gzip.compress(json.dumps({"features": stations}).encode())
        b = json.dumps({"stations": times}).encode()
        self.get = Mock(side_effect=[a, b])
        rows = eu.fetch("fi", term, self.get)
        self.assertEqual([c.args[0] for c in self.get.call_args_list], [CATALOG, CATALOG + "/data"][:self.get.call_count])
        return rows

    def test_sorted_local_search_and_limits(self):
        stations = [station(i) for i in reversed(range(10))]
        times = [measurements(i) for i in range(10)]
        rows = self.read(stations, times, "jyvaskyla VT4")
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["id"], "cam:fi:C0000001")
        self.assertEqual(rows[0]["url"], "https://weathercam.digitraffic.fi/C0000001.jpg")
        self.assertIn("CC BY 4.0", rows[0]["summary"])
        self.assertEqual(rows, self.read(stations[::-1], times[::-1], "Jyväskylä"))
        self.assertEqual(self.read(stations, times, "Helsinki"), [])
        self.assertEqual(self.get.call_count, 1)

    def test_age_and_no_timestamp_churn(self):
        def row(age):
            return self.read([station(1)], [measurements(1, age)])[0]
        self.assertIn("Recent", row(15)["summary"])
        self.assertEqual(row(15)["summary"], row(0)["summary"])
        self.assertIn("Stale", row(16)["summary"])
        self.assertEqual(row(-5)["date"], "")
        self.assertEqual(self.read([station(1)], [measurements(2)])[0]["date"], "")

    def test_suspicious_presets_and_status(self):
        fake = station(2, presets=[{"id": "C0000101", "inCollection": True}])
        removed = station(3, presets=[{"id": "C0000301", "inCollection": False}])
        invalid = station(4, presets=[{"id": "C00004/../x", "inCollection": True}])
        bad = station(1, state="FAULT_DOUBT")
        paused = station(5, collectionStatus="PAUSED")
        rows = self.read([fake, removed, invalid, bad, paused], [measurements(1), measurements(5)])
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(not row["date"] for row in rows))
        self.assertIn("uncertain", rows[0]["summary"])
        self.assertIn("not collecting", rows[1]["summary"])

    def test_unusable_feed_and_decode_limit(self):
        with self.assertRaises(ValueError):
            self.read([], [])
        with self.assertRaises(ValueError):
            self.read([station(2)], [])
        with patch.object(eu, "_LIMIT", 20), self.assertRaises(ValueError):
            self.read([station(2)], [measurements(2)])
        get = Mock()
        with self.assertRaises(ValueError):
            eu.fetch("xx", "", get)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
