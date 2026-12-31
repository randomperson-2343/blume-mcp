"""Pure self-privacy planning and date arithmetic, using synthetic categories only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "scripts"))
import footprint as fp


def review(**options):
    return fp.review({**dict(scope="self", category="broker", first_found="2024-02-01",
                             as_of="2024-03-01"), **options})


def plan(category="audit", **options):
    return fp.plan(dict(scope="self", category=category, **options))


class FootprintTests(unittest.TestCase):
    def test_flat_examples_self_only(self):
        for func, schema, required, example in (
                (fp.plan, fp.PLAN_SCHEMA, fp.PLAN_REQUIRED, fp.PLAN_EXAMPLE),
                (fp.review, fp.REVIEW_SCHEMA, fp.REVIEW_REQUIRED, fp.REVIEW_EXAMPLE)):
            self.assertLessEqual(len(schema), 12)
            self.assertTrue(all(s["type"] in ("string", "integer", "boolean") for s in schema.values()))
            self.assertTrue(all("enum" in s or "pattern" in s for s in schema.values() if s["type"] == "string"))
            original = deepcopy(example)
            out = func(example)
            self.assertEqual(original, example)
            self.assertEqual(out, json.loads(json.dumps(out)))
            self.assertEqual(out["actions_taken"], [])
            for name in required:
                with self.assertRaises(ValueError):
                    func({k:v for k,v in example.items() if k != name})
            for scope in ("other", "*", True, None, "SELF"):
                with self.assertRaises(ValueError):
                    func({**example, "scope": scope})

    def test_no_private_values_or_unexpected_fields(self):
        secret = "private-needle@example.invalid"
        for func, schema, args in [(fp.plan, fp.PLAN_SCHEMA, fp.PLAN_EXAMPLE),
                                   (fp.review, fp.REVIEW_SCHEMA, fp.REVIEW_EXAMPLE)]:
            for bad in [None, [], secret, {**args, secret: 1}, {**args, "target": secret},
                        {**args, "url":"https://example.invalid/"}, {**args, "send":True},
                        {**args, "category": {"provider":secret}},
                        *({**args, field:secret} for field in schema)]:
                with self.assertRaises(ValueError) as cm:
                    func(bad)
                self.assertNotIn(secret, str(cm.exception))

    def test_static_links_and_drafts(self):
        for category, providers in fp._PROVIDERS.items():
            for provider in ["general", *providers]:
                result = plan(category, provider=provider)
                self.assertTrue(result["steps"])
                self.assertTrue(result["links"])
                self.assertEqual(result["actions_taken"], [])
                for link in result["links"]:
                    parsed = urlsplit(link["url"])
                    self.assertEqual(parsed.scheme, "https")
                    self.assertIn(parsed.hostname, {"www.microsoft.com", "www.bing.com", "support.microsoft.com",
                        "support.google.com", "privacy.openai.com", "help.openai.com", "www.thehotline.org",
                        "consumer.ftc.gov", "www.identitytheft.gov", "privacy.ca.gov", "www.optoutprescreen.com",
                        "support.apple.com", "consumer.risk.lexisnexis.com", "haveibeenpwned.com", "suppression.peopleconnect.us"})
                    self.assertIsNone(parsed.username)
                    self.assertIsNone(parsed.password)
                if "draft_only" in result:
                    self.assertRegex(result["draft_only"], r"\[[^\]]+\]")
        self.assertNotIn("draft_only", plan("broker", provider="optoutprescreen"))
        with self.assertRaises(ValueError):
            plan("search", provider="chatgpt")
        with self.assertRaises(ValueError):
            plan("account", source_status="live")

    def test_search_source_and_controls(self):
        for provider in ("google", "bing"):
            live = plan("search", provider=provider, source_status="live")
            gone = plan("search", provider=provider, source_status="gone")
            self.assertFalse({v["url"] for v in live["links"]} & {v["url"] for v in gone["links"]})
            self.assertIn("original", str(gone["steps"]))
            self.assertIn("refresh", str(gone["steps"]))
        self.assertIn("suppression", str(plan("broker")["steps"]))
        self.assertIn("California residents", str(plan("broker", provider="california_drop")["steps"]))
        self.assertIn("training", str(plan("ai", provider="chatgpt")["steps"]))
        self.assertIn("History", str(plan("ai", provider="gemini")["steps"]))
        self.assertIn("sessions", str(plan("account")["steps"]))

    def test_high_risk_replaces_ordinary_actions(self):
        for safety in ("suspected_monitoring", "stalking", "immediate_danger"):
            for result in (plan("source", safety=safety), review(safety=safety),
                           plan("monitoring"), review(category="monitoring")):
                self.assertEqual(result["state"], "safety_first")
                self.assertIsNone(result["next_check"])
                self.assertNotIn("draft_only", result)
                self.assertIn("emergency", result["steps"][0])
                self.assertIn("trusted device", result["steps"][1])
                self.assertIn("preserve", str(result["steps"]))
                self.assertIn("alert", str(result["steps"]))
                self.assertNotIn("follow up", str(result["steps"]))

    def test_calendar_validation_and_sequence(self):
        for bad in ["2023-02-29", "2024-2-01", "2024-02-30", "20240201", "2024-W01-1",
                    "２０２４-０１-０１", "2024-02-01Z", "2024-02-01\n", "9999-12-31", True]:
            with self.assertRaises(ValueError):
                review(as_of=bad)
        for bad in [dict(first_found="2024-03-02"), dict(requested_on="2024-01-31"),
                    dict(response="accepted"), dict(observation="absent"), dict(checked_on="2024-02-09"),
                    dict(checked_on="2024-03-02",observation="absent"),
                    dict(last_clear="2024-02-10", checked_on="2024-02-09", observation="present"),
                    dict(last_clear="2024-02-11")]:
            with self.assertRaises(ValueError):
                review(**bad)
        for days in [0, 181, 1.0, True, "1", -1, None]:
            with self.assertRaises(ValueError):
                review(recheck_days=days)

    def test_request_and_recheck(self):
        self.assertEqual(review()["state"], "needs_action")
        requested = dict(requested_on="2024-02-29")
        pending = review(**requested, recheck_days=5)
        self.assertEqual(pending["state"], "request_pending")
        self.assertEqual(pending["days_since_request"], 1)
        self.assertEqual(pending["next_check"], "2024-03-05")
        self.assertFalse(pending["due_now"])
        for response, state in [("denied", "review_denial"), ("verification_needed","verification_needed"),
                                ("accepted", "verify_outcome")]:
            self.assertEqual(review(**requested,response=response)["state"], state)
        old = review(**requested, observation="absent", checked_on="2024-02-28")
        self.assertEqual(old["state"], "request_pending")
        self.assertEqual(review(**requested, observation="present", checked_on="2024-03-01")["state"], "still_present")
        due = review(requested_on="2024-02-10",recheck_days=10)
        self.assertEqual(due["days_past_personal_reminder"],10)
        self.assertTrue(due["due_now"])
        self.assertEqual(due["next_check"],"2024-03-01")

    def test_recurrence_and_absence(self):
        self.assertEqual(fp.review(fp.REVIEW_EXAMPLE)["state"], "reappeared")
        self.assertTrue(fp.review(fp.REVIEW_EXAMPLE)["recurrence"])
        self.assertFalse(review(checked_on="2024-02-29", observation="present")["recurrence"])
        self.assertEqual(review(checked_on="2024-02-29", observation="uncertain")["state"],"uncertain")
        result = review(checked_on="2024-02-29", observation="absent", recheck_days=7)
        self.assertFalse(result["recurrence"])
        self.assertEqual(result["state"],"absent_at_check")
        self.assertEqual(result["next_check"],"2024-03-07")
        self.assertNotIn("permanently removed", str(result))

    def test_stateless_and_no_io(self):
        original = plan("search", provider="google")
        original["links"][0]["url"] = "changed"
        with patch("socket.socket", side_effect=AssertionError("network")), \
                patch("builtins.open", side_effect=AssertionError("disk")), \
                patch("io.open", side_effect=AssertionError("disk")), \
                patch("subprocess.Popen", side_effect=AssertionError("process")):
            for category in fp._PROVIDERS:
                plan(category)
                review(category=category)
            self.assertNotEqual(plan("search", provider="google"), original)


if __name__ == "__main__":
    unittest.main()
