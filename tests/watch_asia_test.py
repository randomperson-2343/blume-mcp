"""Synthetic snapshots. No image data or network required."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_asia as a

SG_URL = "https://images.data.gov.sg/api/traffic-images/2026/12/00000000-abcd-0000-0000-000000000000.jpg"
HK_URL = "https://tdcctv.data.one.gov.hk/A123.JPG"


def camera(key=1234, url=SG_URL, stamp=None):
    return dict(camera_id=key, image=url, timestamp=stamp)


def singapore(*cameras):
    return json.dumps({"items": [{"cameras": cameras}], "api_info": {"status": "healthy"}}).encode()


def hk(name="Aberdeen Road", key="A123", url=HK_URL):
    return (f"<image-list><image><key>{key}</key><description>{name}</description>"
            f"<district>Southern</district><url>{url}</url></image></image-list>").encode()


class AsiaTests(unittest.TestCase):
    def test_sg_sampling_and_filter(self):
        get = Mock(return_value=singapore(*(camera(key) for key in reversed(range(1000, 1020)))))
        records = a.fetch("sg", "", get)
        self.assertEqual([x["id"] for x in records], ["cam:sg:" + str(k) for k in range(1000, 1008)])
        self.assertEqual(a.fetch("sg", "1019", get)[0]["url"], SG_URL)
        self.assertEqual(a.fetch("sg", "9999", get), [])
        self.assertEqual([call.args for call in get.call_args_list], [(a._SG,)] * 3)

    def test_sg_fresh_stale_unknown(self):
        now = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
        stamp, msg = a._age("2026-01-01T17:45:00+08:00", now)
        self.assertEqual(stamp, (now - timedelta(minutes=15)).isoformat())
        self.assertIn("Recent", msg)
        self.assertIn("Stale", a._age("2026-01-01T09:44:59Z", now)[1])
        for t in [None, "2026-01-01T09:45:00", "2027-01-01T09:45:00Z", "wrongTdate", 24]:
            self.assertIn("unknown", a._age(t, now)[1])

    def test_sg_validation(self):
        for data in [b"[]", b"{}", singapore(), singapore(camera("../7")),
                     singapore(camera(url=SG_URL + "?token=1234")), singapore(camera(url=HK_URL)),
                     singapore(camera(url=SG_URL.replace("images.", "evil."))),
                     singapore(camera(), camera(stamp="2010-01-01T01:01:01Z"))]:
            with self.assertRaises(ValueError):
                a.fetch("sg", "", Mock(return_value=data))

    def test_hk_only_public_links_no_claim_of_freshness(self):
        get = Mock(return_value=hk())
        for query in ["a123", "aberdeen", "Southern", ""]:
            result, = a.fetch("hk", query, get)
            self.assertEqual(result["id"], "cam:hk:A123")
            self.assertEqual(result["url"], HK_URL)
            self.assertEqual(result["date"], "")
            self.assertIn("unknown", result["summary"])
        self.assertEqual(a.fetch("hk", "fictional", get), [])
        self.assertEqual([c.args for c in get.call_args_list], [(a._HK.format("En"),)] * 5)

    def test_hk_chinese_local_filter(self):
        get = Mock(side_effect=[hk("灣仔"), hk("湾仔")])
        self.assertIn("湾仔", a.fetch("hk", "湾仔", get)[0]["title"])
        self.assertEqual([c.args for c in get.call_args_list], [(a._HK.format(lang),) for lang in ("Tc", "Sc")])

    def test_hk_reject_unsafe_and_malformed(self):
        for data in [hk(url=HK_URL.replace("A123", "A456")), hk(url=HK_URL + "?fake"),
                     hk(key="../A123"), hk(url="https://example.org/A123.JPG"),
                     b"<!DOCTYPE image-list>" + hk(), b"<bad>", b"<image-list/>"]:
            with self.assertRaises(ValueError):
                a.fetch("hk", "Aberdeen", Mock(return_value=data))

    def test_unsupported_region_fails_before_network(self):
        get = Mock()
        with self.assertRaises(ValueError):
            a.fetch("fake", "foo", get)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
