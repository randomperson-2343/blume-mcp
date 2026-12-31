"""Synthetic only. Never launch ADB, start a server or connect a phone."""
from datetime import date, timedelta
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "scripts"))
import phone_android as phone


ADB = Path(__file__).resolve().parent / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
TODAY = date.today()
PATCH = (TODAY - timedelta(days=42)).isoformat().encode()
GOOD = (b"private.example/.Reader:private.example/private.example.Second\n"
        b"hidden.example/.Alerts\nmy.private.vpn\ngreen\n" + PATCH + b"\n")


def process(data, code=0):
    child = MagicMock()
    child.__enter__.return_value = child
    child.stdout = io.BytesIO(data)
    child.wait.return_value = code
    child.poll.return_value = code
    return child


class AndroidTests(unittest.TestCase):
    def setUp(self):
        # No test may resolve a real SDK or run an actual subprocess.
        for name, replacement in (
            ("Popen", patch.object(phone.subprocess, "Popen")),
            ("binary", patch.object(phone, "_check_binary")),
            ("env", patch.object(phone, "_environment", return_value={"ADB_MDNS": "0"})),
        ):
            setattr(self, name, replacement.start())
            self.addCleanup(replacement.stop)

    def test_one_fixed_usb_request(self):
        self.Popen.return_value = process(GOOD)
        out = phone.scan(ADB)
        self.assertEqual(out, {"accessibility_services": 2, "notification_listeners": 1,
                               "always_on_vpn": 1, "verified_boot_green": 1, "patch_age_days": 42})
        self.assertTrue(all(type(v) is int for v in out.values()))
        self.assertNotIn("private", str(out))
        self.binary.assert_called_once_with(ADB)
        self.Popen.assert_called_once()
        args, options = self.Popen.call_args
        self.assertEqual(args[0][:-1], [str(ADB), "-H", "127.0.0.1", "-P", "5037",
                                        "-d", "shell", "-n", "-T"])
        self.assertEqual(args[0][-1].split(" && "), [
            'test "$(/system/bin/id -u)" = 2000',
            "/system/bin/settings --user current get secure enabled_accessibility_services",
            "/system/bin/settings --user current get secure enabled_notification_listeners",
            "/system/bin/settings --user current get secure always_on_vpn_app",
            "/system/bin/getprop ro.boot.verifiedbootstate",
            "/system/bin/getprop ro.build.version.security_patch",
        ])
        self.assertFalse(options["shell"])
        self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertEqual(options["stdout"], subprocess.PIPE)
        self.assertEqual(options["stderr"], subprocess.STDOUT)
        self.assertEqual(options["env"], {"ADB_MDNS": "0"})
        self.assertTrue(options["close_fds"])
        self.assertEqual(self.Popen.return_value.wait.call_args.kwargs["timeout"], phone._TIMEOUT)

    def test_null_entries_and_unknown_properties(self):
        self.Popen.return_value = process(b"null\r\n\r\nnull\r\n\r\n\r\n")
        self.assertEqual(phone.scan(ADB), {"accessibility_services": 0,
                                         "notification_listeners": 0, "always_on_vpn": 0})
        tomorrow = (TODAY + timedelta(days=1)).isoformat().encode()
        for state in (b"yellow", b"orange"):
            self.Popen.return_value = process(GOOD.replace(b"green", state).replace(PATCH, tomorrow))
            out = phone.scan(ADB)
            self.assertEqual(out["verified_boot_green"], 0)
            self.assertNotIn("patch_age_days", out)

    def test_no_raw_errors(self):
        for err in (FileNotFoundError("private"), PermissionError("private"),
                    subprocess.TimeoutExpired("private", 1, output=GOOD)):
            self.Popen.side_effect = err
            self.assert_private_failure()
        self.Popen.side_effect = None
        for raw in (b"error: more than one device", b"private unauthorized",
                    b"private offline", b"no devices", b"", GOOD):
            self.Popen.return_value = process(raw, 1)
            self.assert_private_failure()

    def assert_private_failure(self):
        with self.assertRaises(ValueError) as cm:
            phone.scan(ADB)
        self.assertNotIn("private", str(cm.exception))
        self.assertNotIn(str(ADB), str(cm.exception))
        self.assertIsNone(cm.exception.__context__)

    def test_malformed_or_oversized(self):
        for data in (GOOD[:-1], GOOD + b"extra\n", GOOD.replace(b"green", b"\x1b[31mgreen"),
                     GOOD.replace(b".Reader", b"\x00"), GOOD.replace(b".Reader", b"\xff"),
                     GOOD.replace(b"my.private.vpn", b"/bad/path"), GOOD.replace(PATCH, b"2026-02-31"),
                     GOOD.replace(PATCH, b"20250101"), GOOD.replace(b".Alerts", b"x;echo private"),
                     b"x" * (phone._LIMIT + 1) + GOOD):
            self.Popen.return_value = child = process(data)
            self.assert_private_failure()
            self.assertLessEqual(child.stdout.tell(), phone._LIMIT + 1)

    def test_stalled_process_killed(self):
        killed = threading.Event()
        self.Popen.return_value = child = process(b"", -9)
        child.kill.side_effect = killed.set
        child.stdout = MagicMock()
        child.stdout.read.side_effect = lambda n: (killed.wait(1), b"")[1]
        with patch.object(phone, "_TIMEOUT", 0.03):
            self.assert_private_failure()
        self.assertTrue(killed.is_set())
        child.kill.assert_called_once()

    def test_guards_run_before_launch(self):
        self.env.side_effect = PermissionError("private")
        self.assert_private_failure()
        self.binary.assert_not_called()
        self.env.side_effect = None
        self.binary.side_effect = OSError("private")
        self.assert_private_failure()
        self.Popen.assert_not_called()


class LocalOnlyTests(unittest.TestCase):
    def test_remote_and_noninteractive_blocked(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(phone.sys, "stdin") as stdin, \
                patch.object(phone.sys, "stdout") as stdout, patch.object(phone.sys, "stderr") as stderr:
            for stream in [stdin, stdout, stderr]:
                stream.isatty.return_value = False
                with self.assertRaises(ValueError):
                    phone._environment()
                stream.isatty.return_value = True
            for name in phone._REMOTE:
                with patch.dict(os.environ, {name: "private"}), self.assertRaises(ValueError):
                    phone._environment()

    @unittest.skipUnless(sys.platform in ("linux", "darwin"), "POSIX guard")
    def test_drop_interactive_user_environment_and_reject_root(self):
        bad = {"ADB_SERVER_SOCKET": "tcp:example.invalid:5555", "ANDROID_SERIAL": "private",
               "ANDROID_ADB_SERVER_ADDRESS": "private", "ADB_TRACE": "all",
               "ADB_VENDOR_KEYS": "private", "LD_PRELOAD": "private", "PATH": "private"}
        with patch.dict(os.environ, bad, clear=True), patch.object(phone.sys, "stdin"), \
                patch.object(phone.sys, "stdout"), patch.object(phone.sys, "stderr"), \
                patch.object(os, "getuid", return_value=123), patch.object(os, "geteuid", return_value=123) as euid:
            env = phone._environment()
            self.assertEqual(env["PATH"], "/usr/bin:/bin")
            self.assertFalse(set(env) & (set(bad) - {"PATH"}))
            self.assertEqual(env["ADB_MDNS_AUTO_CONNECT"], "0")
            self.assertEqual(env["ADB_MDNS"], "0")
            self.assertEqual(env["ADB_EMU"], "0")
            euid.return_value = 0
            with self.assertRaises(ValueError):
                phone._environment()

    def test_reject_path_tricks(self):
        for path in ("adb", Path("platform-tools/adb"), ADB.with_name("wrapper"),
                     ADB.parent.parent / ADB.name, ADB.parent / ".." / "platform-tools" / ADB.name,
                     Path("//remote/share/platform-tools/adb")):
            with self.assertRaises(ValueError):
                phone._check_binary(path)

    @unittest.skipUnless(sys.platform in ("linux", "darwin"), "POSIX guard")
    def test_reject_unsafe_executable_or_parent(self):
        info = MagicMock(st_mode=stat.S_IFREG | 0o755, st_nlink=1, st_uid=0)
        with patch.object(Path, "lstat", return_value=info), patch.object(os, "access", return_value=True):
            for mode in (stat.S_IFLNK | 0o777, stat.S_IFIFO | 0o700, stat.S_IFREG | 0o775,
                         stat.S_IFREG | 0o4755):
                info.st_mode = mode
                with self.assertRaises(ValueError):
                    phone._check_binary(ADB)
            info.st_mode = stat.S_IFREG | 0o755
            info.st_uid = 987654
            with self.assertRaises(ValueError):
                phone._check_binary(ADB)


if __name__ == "__main__":
    unittest.main()
