"""Synthetic MVT-shaped alerts only. Never read device data or run MVT."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import phone_mvt as mvt


def alert(module="safari_history", level="MEDIUM", **changes):
    row = dict(module=module, level=level, message="sensitive alert text",
               event_time="", event={"query": "sensitive event"},
               matched_indicator=None)
    row.update(changes)
    return row


def indicator():
    return {"type": "domains", "value": "sensitive.invalid",
            "name": "synthetic", "stix2_file_name": "sensitive.stix2"}


class Check(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        for name in ("socket.socket", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            stack.enter_context(patch(name, side_effect=AssertionError("external action")))

    def put(self, data, name="alerts.json"):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
        return path

    def reject(self, path, platform="ios"):
        with self.assertRaises(ValueError) as exc:
            mvt.scan(path, platform)
        self.assertIsNone(exc.exception.__context__)
        self.assertNotIn("sensitive", str(exc.exception))
        self.assertNotIn(str(self.root), str(exc.exception))

    def test_aggregate_counts_alerts_not_iocs_or_duplicate_module_exports(self):
        rows = [alert(level=level) for level in ("INFORMATIONAL", "LOW", "MEDIUM", "HIGH")]
        rows.append(alert(level="CRITICAL", matched_indicator=indicator()))
        path = self.put(rows)
        self.put(rows, "safari_history_detected.json")
        self.put([{"private": "sensitive"}], "safari_history.json")
        self.put(b"sensitive log", "command.log")
        self.put({"target_path": "sensitive"}, "info.json")
        expected = dict(alerts=5, informational=1, low=1, medium=1, high=1,
                        critical=1, indicator_matches=1, reports=1,
                        incomplete=0, platform_unknown=0)
        stream = io.StringIO()
        with patch.object(mvt, "_read", wraps=mvt._read) as read, \
                redirect_stdout(stream), redirect_stderr(stream):
            out = mvt.scan(self.root, "ios")
            self.assertEqual(read.call_count, 1)
            self.assertEqual(read.call_args.args[0], path)
        self.assertEqual(stream.getvalue(), "")
        self.assertTrue(all(type(value) is int for value in out.values()))
        self.assertEqual(out, expected)
        self.assertEqual(out, mvt.scan(path, "ios"))
        self.reject(path, "android")

    def test_android_shards_and_indicator_promotion(self):
        # Current MVT promotes event indicators. Older data can include both.
        first = self.put([alert("aqf_packages", "CRITICAL", matched_indicator=indicator(),
                                event={"matched_indicator": indicator()})],
                         "aqf_packages_detected.json")
        self.put([alert("dumpsys_packages", event={"matched_indicator": indicator()})],
                 "dumpsys_packages_detected.json")
        self.put([alert()], "unrelated/alerts.json")
        single = mvt.scan(first, "android")
        self.assertEqual(single["indicator_matches"], 1)
        self.assertEqual(single["incomplete"], 1)
        out = mvt.scan(self.root, "android")
        self.assertEqual((out["alerts"], out["reports"], out["indicator_matches"]), (2, 2, 2))
        self.assertEqual((out["platform_unknown"], out["incomplete"]), (0, 1))
        self.reject(first)
        self.reject(self.root)

    def test_shared_and_unknown_modules_cannot_confirm_platform(self):
        path = self.put([alert("sms", event_time=None), alert("unknown"),
                         alert("synthetic_plugin")])
        for platform in ("ios", "android"):
            out = mvt.scan(path, platform)
            self.assertEqual((out["platform_unknown"], out["indicator_matches"]), (1, 0))
        self.reject(path, "apple")
        self.reject(path, "android ")
        self.reject(self.put([alert("aqf_packages"), alert("safari_history")]))
        self.reject(self.put([alert("sms")], "aqf_packages_detected.json"))

    def test_reject_missing_empty_and_raw_results(self):
        self.reject(self.root)
        self.reject(self.root / "missing")
        self.reject(self.put([alert()], "sms.json"))
        self.reject(self.put({"mvt_version": "2026.12.28"}, "info.json"))
        self.reject(self.root)
        for bad in (b"", b"\xff", b"[", [], {}, [None], [1], ["sensitive"],
                    {"alerts": [alert()]}, [{"level": "WARNING", "message": "sensitive"}],
                    [{"matched_indicator": indicator()}], [alert(), {}]):
            self.reject(self.put(bad))

    def test_invalid_record_invalidates_whole_report(self):
        for bad in (alert(level="ERROR"), alert(level=40), alert(event="sensitive"),
                    alert(event_time=[]), alert(message=None), alert(message=" "),
                    alert(module="../sensitive"), alert(module=None), alert(extra=1),
                    alert(matched_indicator={}), alert(matched_indicator="sensitive"),
                    alert(matched_indicator={"type": "domains", "value": []})):
            self.reject(self.put([alert(), bad]))
        missing = alert()
        del missing["matched_indicator"]
        self.reject(self.put([missing]))
        original = json.dumps([alert()])
        for raw in (original.replace('"level":', '"level":"HIGH","level":'),
                    original.replace('"sensitive event"', 'NaN'),
                    original.replace('"sensitive event"', '1e9999'),
                    "[" * 3000 + "]" * 3000):
            self.reject(self.put(raw.encode()))

    def test_limits_apply_across_all_selected_files(self):
        path = self.put([alert()], "safari_history_detected.json")
        self.put([alert("sms")], "sms_detected.json")
        for name, value in (("_MAX_FILES", 1), ("_MAX_ENTRIES", 1),
                            ("_MAX_ALERTS", 1), ("_MAX_BYTES", path.stat().st_size)):
            with patch.object(mvt, name, value):
                self.reject(self.root)
                self.assertEqual(mvt.scan(path, "ios")["alerts"], 1)
        with patch.object(mvt, "_MAX_BYTES", 5):
            self.reject(path)

    def test_reject_nonlocal_and_special_paths(self):
        path = self.put([alert()])
        self.reject(str(path))
        self.reject(Path("alerts.json"))
        self.reject(self.root / ".." / self.root.name / path.name)
        self.reject(Path("//sensitive.invalid/share/alerts.json"))
        self.reject(self.root / "sensitive\n" / path.name)
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / "sms_detected.json")
            self.reject(self.root / "sms_detected.json")
            self.reject(self.root)

    def test_no_file_or_parent_symlinks_or_hardlinks(self):
        path = self.put([alert()], "sensitive/alerts.json")
        try:
            (self.root / "linked").symlink_to(path.parent, target_is_directory=True)
            (self.root / "alerts.json").symlink_to(path)
        except OSError:
            self.skipTest("local symlink support required")
        self.reject(self.root / "linked" / "alerts.json")
        self.reject(self.root / "linked")
        self.reject(self.root / "alerts.json")
        self.reject(self.root)
        self.reject(path.parent / "sms_detected.json")
        os.link(path, self.root / "hardlink")
        self.reject(path)
        self.reject(path.parent)

    def test_link_replacement_between_directory_listing_and_read(self):
        path = self.put([alert()])
        target = self.put([alert()], "sensitive/alerts.json")
        original = mvt._names

        def replace(*args):
            names = original(*args)
            path.unlink()
            try:
                path.symlink_to(target)
            except OSError:
                self.skipTest("local symlink support required")
            return names

        with patch.object(mvt, "_names", side_effect=replace):
            self.reject(self.root)


if __name__ == "__main__":
    unittest.main()
