"""Apple's documented field layout, generated data only. No actual devices."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import phone_ios as ios


ACCESS = {
    "accessor": {"identifier": "org.example.private", "identifierType": "bundleID"},
    "category": "camera", "identifier": "5F1696EA-6DA3-4EAB-A58B-728C2AC38B5E",
    "kind": "intervalBegin", "timeStamp": "2025-09-15T13:02:54.205-07:00", "type": "access",
}
NETWORK = {
    "domain": "private.example", "firstTimeStamp": "2025-09-15T13:02:51Z",
    "context": "sensitive.example", "timeStamp": "2025-09-15T13:03:02Z",
    "domainType": 1, "initiatedType": "AppInitiated", "hits": 12,
    "type": "networkActivity", "domainOwner": "Private Company", "bundleID": "org.example.private",
}


class AppleExport(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.report = self.home / "private.ndjson"
        self.info = self.home / "Info.plist"
        self.io = io.StringIO()
        stack.enter_context(redirect_stdout(self.io))
        stack.enter_context(redirect_stderr(self.io))
        for name in ("socket.socket", "socket.getaddrinfo", "subprocess.Popen"):
            blocked = stack.enter_context(patch(name, side_effect=AssertionError))
            self.addCleanup(blocked.assert_not_called)

    def tearDown(self):
        self.assertEqual(self.io.getvalue(), "")

    def export(self, *rows):
        return b"\xef\xbb\xbf\r\n" + b"\r\n".join(json.dumps(row).encode() for row in rows)

    def rejected(self, func, *args):
        with self.assertRaises(ValueError) as raised:
            func(*args)
        self.assertIsNone(raised.exception.__context__)
        for token in ("private", "sensitive", str(self.home), ACCESS["identifier"]):
            self.assertNotIn(token, str(raised.exception))

    def test_apple_export_intervals_and_network(self):
        share = dict(ACCESS, category="screenRecording", identifier="private",
                     broadcaster={"identifier": "org.example.system", "identifierType": "bundleID"})
        data = self.export(dict(ACCESS, kind="intervalEnd"), ACCESS, ACCESS, share, NETWORK,
                           dict(NETWORK, domain="Private.Example.", hits=8),
                           dict(NETWORK, domain="new.example", hits=1, domainType=2,
                                bundleID="org.example.other", initiatedType="NonAppInitiated"))
        expected = {"camera_accesses": 1, "microphone_accesses": 0, "location_accesses": 0,
                    "screen_recording_accesses": 1, "contacts_accesses": 0, "photos_accesses": 0,
                    "media_library_accesses": 0, "other_accesses": 0, "access_intervals": 2,
                    "unpaired_intervals": 1, "distinct_apps": 2, "unique_domains": 2,
                    "network_records": 3, "network_hits": 21, "potential_tracking_domains": 1}
        for suffix in (".ndjson", ".jsonl", ".JSON"):
            path = self.report.with_suffix(suffix)
            path.write_bytes(data)
            result = ios.scan(path)
            self.assertEqual(result, expected)
            self.assertTrue(all(type(v) is int for v in result.values()))
            self.assertEqual(path.read_bytes(), data)

    def test_category_counts_and_no_untrusted_keys(self):
        categories = ("camera", "location", "microphone", "contacts", "photos", "mediaLibrary",
                      "screenRecording", "sensitive_other")
        self.report.write_bytes(self.export(*(dict(ACCESS, category=c, identifier=c) for c in categories)))
        result = ios.scan(self.report)
        self.assertEqual(result["access_intervals"], 8)
        self.assertEqual(result["unpaired_intervals"], 8)
        self.assertEqual(result["other_accesses"], 1)
        self.assertTrue(all(result[key] == 1 for key in ios._CATEGORIES.values()))
        self.assertNotIn("sensitive", json.dumps(result))
        self.assertNotIn("private", json.dumps(result))

    def test_exact_indicators(self):
        hosts = ("PRIVATE.EXAMPLE.", "private.example", "sub.private.example",
                 "private.example.other", "Key.example", "192.0.2.13", "localhost")
        self.report.write_bytes(self.export(*(dict(NETWORK, domain=v) for v in hosts)))
        result = ios.scan(self.report, frozenset(("Private.Example.", "key.example", "sensitive.example")))
        self.assertEqual(result["indicator_matches"], 1)
        self.assertEqual(result["unique_domains"], 6)
        self.assertEqual(ios.scan(self.report, {"other.example"})["indicator_matches"], 0)
        self.assertNotIn("indicator_matches", ios.scan(self.report, []))
        for bad in ({"*.example"}, {"private.example.."}, {"https://private.example"},
                    {"localhost"}, {"192.0.2.13"}, "private.example", {None}):
            self.rejected(ios.scan, self.report, bad)

    def test_no_partial_results_from_invalid_rows(self):
        rows = [None, {}, [], {"type": "private"}, dict(ACCESS, kind="launch"),
                dict(ACCESS, accessor={}), dict(ACCESS, category=""),
                dict(ACCESS, identifier=True), dict(ACCESS, category="microphone"),
                dict(ACCESS, accessor={"identifier": "org.example.other"}),
                dict(NETWORK, domain=""), dict(NETWORK, domainType=True),
                dict(NETWORK, domain="https://private.example"),
                dict(NETWORK, domainType=8), dict(NETWORK, hits=True), dict(NETWORK, hits=-1),
                dict(NETWORK, hits=2**31), dict(NETWORK, hits=3.2), dict(NETWORK, bundleID=None)]
        for row in rows:
            self.report.write_bytes(self.export(ACCESS, row))
            self.rejected(ios.scan, self.report)
        self.report.write_bytes(self.export(NETWORK, dict(NETWORK, hits=2**31 - 1)))
        self.rejected(ios.scan, self.report)

    def test_malformed_or_excess_data(self):
        for data in (b"", b"\n \t\r\n", b"private", b'\xff', b'{"type":"access","type":"private"}',
                     self.export(NETWORK) + b"\n{", self.export(dict(ACCESS, private=float("nan"))),
                     b"[" * 3000, self.export(dict(NETWORK, context="x" * 131072))):
            self.report.write_bytes(data)
            self.rejected(ios.scan, self.report)
        with patch.object(ios, "_MAX_ROWS", 2):
            self.report.write_bytes(self.export(NETWORK, NETWORK, NETWORK))
            self.rejected(ios.scan, self.report)

    def test_backup_reads_only_selected_metadata(self):
        files = {"Installed Applications": ["org.example.private", "org.example.private", "org.example.other"],
                 "Applications": {"org.example.extra": {"opaque": b"sensitive"}},
                 "Device Name": "private", "Phone Number": "sensitive"}
        (self.home / "Manifest.db").write_bytes(b"private")
        for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
            raw = plistlib.dumps(files, fmt=fmt)
            self.info.write_bytes(raw)
            with patch.object(ios.device_review, "_small_file", wraps=ios.device_review._small_file) as read:
                result = ios.backup(self.home, frozenset(("org.example.private", "org.example.extra")))
                read.assert_called_once_with(self.info, 32 * 1024**2)
            self.assertEqual(result, {"installed_apps": 2, "indicator_matches": 1})
            self.assertEqual(ios.backup(self.info), {"installed_apps": 2})
            self.assertEqual(self.info.read_bytes(), raw)

    def test_backup_absent_or_limited_inventory(self):
        self.info.write_bytes(plistlib.dumps({"Applications": {"org.example.private": {}}}))
        self.assertEqual(ios.backup(self.info, {"org.example"}),
                         {"installed_apps": 1, "indicator_matches": 0})
        self.info.write_bytes(plistlib.dumps({"Installed Applications": []}))
        self.assertEqual(ios.backup(self.info), {"installed_apps": 0})
        for value in ([], {}, {"Applications": []}, {"Installed Applications": "private"},
                      {"Installed Applications": [False]}, {"Installed Applications": [""]}):
            self.info.write_bytes(plistlib.dumps(value))
            self.rejected(ios.backup, self.info)

    def test_backup_malformed(self):
        for data in (b"", b"private", b"<plist><dict><key>private", b"bplist00" + b"\xff" * 32,
                     b'<?xml version="1.0"?><!DOCTYPE plist [<!ENTITY x "private">]><plist>&x;</plist>'):
            self.info.write_bytes(data)
            self.rejected(ios.backup, self.info)

    def test_unsupported_and_oversized_paths(self):
        for func, path in ((ios.scan, self.report), (ios.backup, self.info)):
            self.rejected(func, path)
            self.rejected(func, Path(path.name))
            self.rejected(func, str(path))
            with path.open("wb") as f:
                f.truncate(32 * 1024**2 + 1)
            self.rejected(func, path)
        self.rejected(ios.scan, self.home)
        self.rejected(ios.scan, self.info)
        self.rejected(ios.backup, self.report)

    def test_links_refused(self):
        self.report.write_bytes(self.export(NETWORK))
        self.info.write_bytes(plistlib.dumps({"Installed Applications": []}))
        other = self.home / "other"
        other.mkdir()
        try:
            (other / self.report.name).symlink_to(self.report)
            (other / self.info.name).symlink_to(self.info)
            alias = self.home / "alias"
            alias.symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("Creating symlinks is unavailable.")
        for folder in (other, alias):
            self.rejected(ios.scan, folder / self.report.name)
            self.rejected(ios.backup, folder)
        os.link(self.report, self.home / "second.ndjson")
        self.rejected(ios.scan, self.report)


if __name__ == "__main__":
    unittest.main()
