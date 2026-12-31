"""Exercise Watch against real temporary SQLite databases, fake clocks and offline feeds."""
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from io import BytesIO, StringIO
import os
from pathlib import Path
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit/scripts"))
import watch as w
import watch_cli as cli


def row(key="a", **fields):
    return dict({"id": key, "title": "Example", "summary": "An update", "source": "Bulletin",
                 "grade": "official", "date": "2025-06-20", "url": "https://example.org/" + key}, **fields)


class WatchTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.stub(Path, "home", return_value=self.home)
        self.clock = self.stub(w, "now", return_value=1750000000)
        self.sleep = self.stub(w.time, "sleep")
        self.opener = self.stub(w, "build_opener")
        self.opener.return_value.open.side_effect = AssertionError("Unexpected request")
        self.db = w.store()
        self.addCleanup(self.db.close)
        self.topic = w.add(self.db, "world", "trade", 15)
        self.token = "1" * 32
        self.settings(permission=w.VERSION, worker=self.token)
        self.fetch = self.stub(w.adapter("world"), "fetch", return_value=[row()])

    def stub(self, obj, attr, **kwargs):
        mock = patch.object(obj, attr, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def settings(self, **pairs):
        with self.db:
            for key, val in pairs.items():
                w.put(self.db, key, val)

    def status(self):
        return w.topics(self.db)[0]

    def poll(self, rows, topic=None):
        self.fetch.return_value = rows
        return w.check(self.db, topic or self.topic, force=True)

    def test_new_and_changed_items_after_first_success(self):
        self.assertEqual(w.freshness(self.status()), "awaiting first check")
        self.assertEqual(self.poll([row(), row()]), 0)
        baseline, = w.items(self.db)
        self.assertEqual(baseline["change"], "baseline")
        self.assertEqual(self.status()["found"], 1)
        self.assertEqual(w.items(self.db, unread=True), [])
        self.clock.return_value += 900
        self.assertEqual(self.poll([row()]), 0)
        self.assertEqual(w.items(self.db), [baseline])
        changed = [row(summary="Correction"), row("b"), row("b")]
        self.assertEqual(self.poll(changed), 2)
        results = {x["id"]: x for x in w.items(self.db, unread=True)}
        self.assertEqual(results["a"]["number"], baseline["number"])
        self.assertEqual(results["a"]["change"], "updated")
        self.assertEqual(results["b"]["change"], "new")
        self.assertEqual(self.poll(changed), 0)
        self.assertEqual(len(w.items(self.db, unread=True)), 2)

    def test_successful_empty_baseline_and_partial_results(self):
        self.assertEqual(self.poll([]), 0)
        index = row(partial=True, summary="Index only")
        self.assertEqual(self.poll([index]), 1)
        self.assertTrue(w.items(self.db)[0]["partial"])
        self.assertEqual(self.poll([row()]), 1)
        detailed = w.items(self.db)
        self.assertFalse(detailed[0].get("partial"))
        self.assertEqual(self.poll([index]), 0)
        self.assertEqual(w.items(self.db), detailed)

    def test_rollback_entire_batch_keeps_last_good_state(self):
        self.poll([row()])
        snapshot = w.items(self.db)
        last_success = self.status()["success"]
        for bad in ([row("b"), row(grade="confirmed")], [row(summary="changed"), row("b", source="")],
                    [row("c"), row("d", url="file:///tmp/example")], [row()] * 101, None):
            self.clock.return_value += 900
            self.assertEqual(self.poll(bad), 0)
            self.assertEqual(w.items(self.db), snapshot)
            self.assertEqual(self.status()["success"], last_success)
            self.assertEqual(self.status()["found"], 1)
            self.assertEqual(self.status()["lease"], "")
            self.assertTrue(w.freshness(self.status()).startswith("stale"))
        self.assertEqual(self.poll([row("b")]), 1)
        self.assertEqual(self.status()["failures"], 0)

    def test_safe_records_and_citations(self):
        item = w.record(row(title="One\x1b\u202e\nTwo", summary="A"*2000,
                            source="A"*200, contact="private", raw="private"))
        self.assertEqual(item["title"], "One Two")
        self.assertEqual(len(item["summary"]), 1800)
        self.assertEqual(len(item["source"]), 160)
        self.assertNotIn("private", str(item))
        for url in ("javascript:test", "https:///bad", "https://user@host", "https://host/a b",
                    "https://host/\n", "https://host/\\x", "https://host/" + "a"*2048):
            with self.subTest(url=url[:40]), self.assertRaises(ValueError):
                w.record(row(url=url))

    def test_record_retention_and_deletion_are_per_topic(self):
        other = w.add(self.db, "world", "shipping", 1440)
        self.poll([row()], other)
        with patch.object(w, "MAX_RECORDS", 2):
            for key in ("a", "b", "c"):
                self.poll([row(key)])
                self.clock.return_value += 900
        self.assertEqual([r["id"] for r in w.items(self.db, topic=self.topic)], ["c", "b"])
        self.assertEqual(len(w.items(self.db, limit=1)), 1)
        w.edit(self.db, self.topic, "delete")
        self.assertEqual([r["topic"] for r in w.items(self.db)], [other])
        self.assertEqual(self.db.execute("SELECT count(*) FROM records").fetchone()[0], 1)

    def test_topic_constraints(self):
        for query in (" ", "a\nb", "a"*151, "a@b", "<script>", "https://example.org"):
            with self.assertRaises(ValueError):
                w.add(self.db, "world", query, 60)
        for minutes in (14, 1441, True, "60", 15.0):
            with self.assertRaises(ValueError):
                w.add(self.db, "world", "shipping", minutes)
        with self.assertRaises(sqlite3.IntegrityError):
            w.add(self.db, "world", " trade ", 120)
        for i in range(w.MAX_WATCHES - 1):
            w.add(self.db, "world", f"topic {i}", 60)
        with self.assertRaises(ValueError):
            w.add(self.db, "world", "extra", 60)
        self.assertEqual(len(w.topics(self.db)), w.MAX_WATCHES)

    def test_version_token_and_profile_boundaries(self):
        self.settings(permission="old")
        with self.assertRaises(ValueError):
            w.edit(self.db, self.topic, "share", "pi")
        w.check(self.db, self.topic, force=True)
        self.settings(permission=w.VERSION)
        for token in ("", "expired"):
            w.check(self.db, self.topic, worker=token, force=True)
        self.fetch.assert_not_called()
        w.check(self.db, self.topic, worker=self.token)
        self.fetch.assert_called_once()
        self.assertFalse(w.items(self.db, shared="pi"))
        with self.assertRaises(ValueError):
            w.edit(self.db, self.topic, "share", "unknown")
        for profile in ("pi", "hermes"):
            w.edit(self.db, self.topic, "share", profile)
            self.assertEqual(w.items(self.db, shared=profile), w.items(self.db))
        self.assertFalse(w.items(self.db, shared="pi"))
        self.assertFalse(w.topics(self.db, shared="pi"))
        w.edit(self.db, self.topic, "private")
        self.assertFalse(w.items(self.db, shared="hermes"))

    def test_stop_during_check_discards_response_and_revokes_permissions(self):
        self.poll([row()])
        self.settings(contact="Example example@example.org")
        w.edit(self.db, self.topic, "share", "pi")
        def revoke(*args):
            with closing(w.store()) as other:
                w.stop(other)
            return [row("late")]
        self.fetch.side_effect = revoke
        self.assertEqual(w.check(self.db, self.topic, force=True), 0)
        self.assertEqual([r["id"] for r in w.items(self.db)], ["a"])
        self.assertFalse(w.items(self.db, shared="pi"))
        for key in ("worker", "permission", "contact"):
            self.assertEqual(w.value(self.db, key), "")
        self.fetch.reset_mock()
        w.check(self.db, self.topic, force=True)
        self.fetch.assert_not_called()

    def test_pause_blocks_next_request_and_resume_keeps_topic_private(self):
        w.edit(self.db, self.topic, "share", "pi")
        def pause(kind, query, get):
            with closing(w.store()) as other:
                w.edit(other, self.topic, "pause")
            get("https://news.google.com/rss/search")
        self.fetch.side_effect = pause
        w.check(self.db, self.topic)
        self.opener.assert_not_called()
        self.assertEqual(w.freshness(self.status()), "paused")
        self.assertEqual(self.status()["failures"], 0)
        with self.assertRaises(ValueError):
            w.edit(self.db, self.topic, "share", "pi")
        w.check(self.db, self.topic, force=True)
        self.fetch.assert_called_once()
        w.edit(self.db, self.topic, "resume")
        self.assertFalse(w.topics(self.db, shared="pi"))
        self.fetch.side_effect = None
        w.check(self.db, self.topic)
        self.assertEqual(w.freshness(self.status()), "checked")

    def test_concurrent_checks_and_stale_lease(self):
        def race(*args):
            with closing(w.store()) as other:
                self.assertGreater(w.topics(other)[0]["until_time"], w.now())
                self.fetch.side_effect = None
                self.fetch.return_value = [row("newer")]
                w.check(other, self.topic, force=True)
                self.assertFalse(w.items(other))
                self.clock.return_value = w.topics(other)[0]["until_time"] + 1
                w.check(other, self.topic, force=True)
            return [row("late")]
        self.fetch.side_effect = race
        w.check(self.db, self.topic)
        self.assertEqual(self.fetch.call_count, 2)
        self.assertEqual([r["id"] for r in w.items(self.db)], ["newer"])
        self.assertEqual(self.status()["until_time"], 0)
        self.assertFalse(self.status()["error"])

    def test_schedule_backoff_and_recovery(self):
        self.fetch.side_effect = [HTTPError("private", 503, "private", {}, None),
                                  OSError("private"), ValueError("private"), [row()]]
        for failures, delay in enumerate((900, 1800, 3600), 1):
            w.check(self.db, self.topic)
            t = self.status()
            self.assertEqual(t["failures"], failures)
            self.assertEqual(t["success"], 0)
            self.assertEqual(t["due"], w.now() + delay)
            self.assertTrue(t["error"])
            self.assertNotIn("private", t["error"])
            self.clock.return_value += delay-1
            w.check(self.db, self.topic)
            self.assertEqual(self.fetch.call_count, failures)
            self.clock.return_value += 1
        self.assertEqual(w.check(self.db, self.topic), 0)
        self.assertEqual(w.items(self.db)[0]["change"], "baseline")
        self.assertEqual(self.status()["failures"], 0)
        self.assertEqual(self.status()["due"], w.now()+900)
        self.clock.return_value += 1000
        self.assertEqual(w.freshness(self.status()), "overdue")

    def test_readonly_store(self):
        self.poll([row()])
        with closing(w.store(readonly=True)) as reader:
            self.assertEqual(w.items(reader), w.items(self.db))
            with self.assertRaises(sqlite3.OperationalError):
                w.put(reader, "worker", "change")

    @unittest.skipUnless(os.name == "posix", "POSIX file modes and links")
    def test_private_file_modes_and_links(self):
        self.db.close()
        path = self.home / ".blume-watch/watch.sqlite3"
        for target, mode in ((path.parent, 0o700), (path, 0o600)):
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), mode)
            target.chmod(mode | 0o004)
            with self.assertRaises(PermissionError):
                w.store()
            target.chmod(mode)
        for suffix in ("-journal", "-wal", "-shm"):
            link = Path(str(path) + suffix)
            link.symlink_to(self.home / "outside")
            with self.assertRaises(PermissionError):
                w.store(readonly=True)
            link.unlink()
        target = self.home / "original"
        os.link(path, target)
        with self.assertRaises(PermissionError):
            w.store()
        path.unlink()
        path.symlink_to(target)
        with self.assertRaises(PermissionError):
            w.store()

    def test_worker_polls_due_only_notifies_changes_and_exits_on_stop(self):
        paused = w.add(self.db, "world", "shipping", 60)
        w.edit(self.db, paused, "pause")
        self.settings(notify="yes")
        self.fetch.side_effect = [[row()], [row(), row("second")]]
        def tick(seconds):
            self.assertTrue(cli.running(self.db))
            if self.sleep.call_count >= 3:
                w.stop(self.db)
            else:
                self.clock.return_value += 450
        self.sleep.side_effect = tick
        with closing(w.store()) as other, patch.object(w, "store", return_value=other), \
                patch.object(cli, "notify") as notify:
            cli.worker("stale")
            self.sleep.assert_not_called()
            cli.worker(self.token)
            notify.assert_called_once_with(1)
        self.assertFalse(cli.running(self.db))
        self.assertEqual(self.fetch.call_count, 2)
        self.assertFalse(w.items(self.db, topic=paused))
        self.assertEqual([x["id"] for x in w.items(self.db, unread=True)], ["second"])

    def test_start_needs_consent_and_failed_launch_revokes_access(self):
        w.stop(self.db)
        with patch.object(cli.subprocess, "Popen", side_effect=OSError) as launch, \
                patch("builtins.input", side_effect=["", "START"]), redirect_stdout(StringIO()):
            cli.start(self.db)
            launch.assert_not_called()
            self.assertFalse(w.enabled(self.db))
            cli.start(self.db)
            launch.assert_called_once()
            self.assertFalse(w.enabled(self.db))
            self.assertFalse(w.value(self.db, "worker"))

    def test_limits_block_unapproved_urls_and_roll_over_daily(self):
        provider = w.adapter("world")
        get = w.reader(self.db, provider, lambda: True)
        target = "https://news.google.com/feed"
        for link in ("http://news.google.com/feed", "https://news.google.com.example.org",
                     "https://example.org@news.google.com", target+"#x", target+"\\x", target+"a"*4096):
            with self.assertRaises(w.WatchError):
                get(link)
        with patch.object(w, "public_get", return_value=b"ok") as send, \
                patch.object(w, "DAILY", 3), patch.object(w, "datetime") as clock:
            clock.now.return_value = datetime(2025, 6, 20, tzinfo=timezone.utc)
            for _ in range(3):
                self.assertEqual(get(target), b"ok")
            with self.assertRaisesRegex(w.WatchError, "request limit"):
                get(target)
            with self.assertRaisesRegex(w.WatchError, "daily limit"):
                w.reader(self.db, provider, lambda: True)(target)
            self.assertEqual(send.call_count, 3)
            clock.now.return_value = datetime(2025, 6, 21, tzinfo=timezone.utc)
            w.reader(self.db, provider, lambda: True)(target)
            self.assertEqual(send.call_count, 4)
            self.assertEqual([tuple(x) for x in self.db.execute("SELECT * FROM budget")], [("2025-06-21", 1)])

    def test_sec_contact_required_filtered_and_scoped(self):
        provider = w.adapter("insiders")
        target = "https://data.sec.gov/example"
        contact = "Example example@example.org"
        for bad in ("", "private", contact+"\r\nX: injected", "A"*61+" example@example.org"):
            self.settings(contact=bad)
            with self.assertRaisesRegex(w.WatchError, "SEC contact"):
                w.reader(self.db, provider, lambda: True)(target)
        self.opener.assert_not_called()
        self.settings(contact=contact)
        get = w.reader(self.db, provider, lambda: True)
        with patch.object(w, "public_get", return_value=b"ok") as send:
            for url in (target, "https://www.sec.gov/example", "https://disclosures-clerk.house.gov/example"):
                get(url, {"User-Agent":"ignored", "Authorization":"ignored", "Cookie":"ignored",
                          "Accept":"application/xml", "Accept-Language":"en"})
                headers = send.call_args.args[1]
                self.assertNotIn("ignored", str(headers))
                self.assertEqual(headers["Accept"], "application/xml")
                self.assertEqual(contact in headers["User-Agent"], ".sec.gov/" in url)
        self.assertEqual(self.sleep.call_count, 2)

    def test_response_size_status_and_redirects(self):
        url = "https://example.org/feed"
        limit = 8 << 20
        def response(size, status=200, final=url):
            stream = BytesIO(b"x"*size)
            stream.status, stream.url = status, final
            return stream
        open_url = self.opener.return_value.open
        open_url.side_effect = [response(1, 302), response(1, 404),
                                response(1, final=url+"/other"), response(limit+1), response(limit)]
        for _ in range(4):
            with self.assertRaises(w.WatchError):
                w.public_get(url)
        self.assertEqual(len(w.public_get(url)), limit)
        handler = self.opener.call_args.args[0]
        self.assertIsInstance(handler, w.NoRedirect)
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, url+"/other"))
        self.assertGreater(open_url.call_args.kwargs["timeout"], 0)


if __name__ == "__main__":
    unittest.main()
