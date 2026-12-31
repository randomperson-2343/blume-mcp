"""Offline tests for public area totals. Uses only synthetic records."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch_cameras as c

SAMPLE = 'North,12.34567,-54.34987,Demo,8,https://records.example.org/list?a=1&b=2,2025-04-01'


class CameraTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        mock = patch.object(Path, "home", return_value=self.home)
        mock.start()
        self.addCleanup(mock.stop)
        self.path = self.home / "snapshot.csv"

    def csv(self, *rows, header=c.HEADER):
        self.path.write_text("\ufeff" + header + "\n" + "\n".join(rows), encoding="utf-8")
        return c.read_csv(self.path)

    def test_demo_cli_stays_offline(self):
        log = StringIO()
        with patch("builtins.input", return_value="1"), patch("socket.socket", side_effect=AssertionError), \
                patch("watch_cameras.secret", side_effect=AssertionError), redirect_stdout(log):
            c.main()
        files = list((self.home / ".blume-watch/maps").glob("*.html"))
        self.assertEqual(len(files), 1)
        html = files[0].read_text(encoding="utf-8")
        self.assertIn(str(files[0]), log.getvalue())
        self.assertIn("Fictional example", html)
        self.assertIn("43+ reported cameras", html)
        self.assertIn("7 areas", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotRegex(html, r"(?i)<(?:script|iframe|img|link|form)\b|\bsrc=|url\(")

    def test_cancel_before_read(self):
        with patch("builtins.input", side_effect=["2", "cancel"]), \
                patch("watch_cameras.secret", return_value=str(self.path)), \
                patch("watch_cameras.read_csv", side_effect=AssertionError), redirect_stdout(StringIO()):
            c.main()
        self.assertFalse((self.home / ".blume-watch").exists())

    def test_html_escaped_and_raw_center_omitted(self):
        html = c.render(self.csv(SAMPLE.replace("North", "<script>alert(1)").replace("Demo", "</h2> & <img>")))
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;/h2&gt; &amp; &lt;img&gt;", html)
        self.assertIn("list?a=1&amp;b=2", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img>", html)
        self.assertNotIn("12.34567", html)
        self.assertNotIn("-54.34987", html)

    def test_delta_only_for_known_pairs(self):
        prior = SAMPLE.replace("2025-04", "2025-03")
        earlier = self.csv(prior.replace(",8,", ",5,"), prior.replace("Demo", "Other"))
        today = self.csv(SAMPLE, SAMPLE.replace("Demo", "New").replace(",8,", ",,"))
        html = c.render(today, earlier)
        self.assertIn("<td>+3</td>", html)
        self.assertEqual(html.count("<td>Unlisted</td>"), 2)
        self.assertEqual(html.count("<td>Unknown</td>"), 2)
        self.assertIn("8+ reported cameras", html)
        with self.assertRaises(ValueError):
            c.render(earlier, today)
        with self.assertRaises(ValueError):
            c.render(today, today)

    def test_unknown_zero_distinct(self):
        for count, expected, label in (("", "?", "unknown"), ("0", "0", "zero"), ("19", "19", "positive")):
            data = self.csv(SAMPLE.replace(",8,", f",{count},"))
            self.assertEqual(c._total(data.values()), (expected, label))

    def test_invalid_sources(self):
        for url in ("http://example.org", "javascript:foo", "https://u@host.com", "file:///etc",
                    "https://localhost", "https://foo.local", "https://127.0.0.1", "https://foo.com:999",
                    "https://foo.com\\x", 'https://foo.com/"onload="', "https://foo.com/white space"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.csv(SAMPLE.replace(SAMPLE.split(",")[5], url))

    def test_invalid_records(self):
        for original, replacement in (("12.34567", "nan"), ("-54.34987", "-188"), ("12.34567", "99"),
                                      (",8,", ",-1,"), (",8,", ",1.1,"), ("North", "a" * 65),
                                      ("North", "a\u202eb"), ("Demo", ""), ("2025-04", "2025-13")):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.csv(SAMPLE.replace(original, replacement))
        for rows in ((), (SAMPLE + ",camera-id",), (SAMPLE, SAMPLE.lower()),
                     (SAMPLE, SAMPLE.replace("Demo", "More").replace("12.34567", "20")),
                     (SAMPLE, SAMPLE.replace("Demo", "More").replace("04-01", "04-02")),
                     [SAMPLE.replace("Demo", str(i)) for i in range(513)],
                     [SAMPLE.replace("North", str(i)) for i in range(61)]):
            with self.assertRaises(ValueError):
                self.csv(*rows)
        with self.assertRaises(ValueError):
            self.csv(SAMPLE, header="device,lat,lon,vendor,count,source,date")

    def test_file_checks(self):
        self.path.write_bytes(b"a" * (c.LIMIT + 1))
        with self.assertRaises(ValueError):
            c.read_csv(self.path)
        with self.assertRaises(ValueError):
            c.read_csv(Path("snapshot.csv"))
        with self.assertRaises(ValueError):
            c.read_csv(self.path.with_suffix(".txt"))

    @unittest.skipUnless(os.name == "posix", "POSIX file checks")
    def test_links_and_permissions(self):
        self.csv(SAMPLE)
        link = self.home / "other.csv"
        link.symlink_to(self.path)
        with self.assertRaises(ValueError):
            c.read_csv(link)
        first = c.save("hello")
        second = c.save("world")
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_text(), "hello")
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(first.parent.stat().st_mode), 0o700)
        first.parent.chmod(0o755)
        with self.assertRaises(PermissionError):
            c.save("other")
        directory = first.parent
        target = self.home / "outside"
        directory.rename(target)
        directory.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            c.save("no")


if __name__ == "__main__":
    unittest.main()
