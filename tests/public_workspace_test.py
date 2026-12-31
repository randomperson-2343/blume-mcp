"""Synthetic public workspaces. No private data, downloads or GUI required."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "scripts"))
import blume_mcp as mcp
import drive_evidence
import engine
import public_workspace as workspace
import social_import


def call(case, name, **args):
    tool = next(t for t in mcp.PRIVATE if t["name"] == "blume_" + name)
    result = mcp._call(case, tool, args)
    if result["isError"]:
        raise AssertionError(result)
    return json.loads(result["content"][0]["text"])


POST = dict(platform="forum", key="post:1", post_id="1", text="Public note",
            at="2026-12-10T12:00:00Z", visibility="public", metrics={"likes": 5})


class PublicWorkspace(unittest.TestCase):
    def test_blank(self):
        first = workspace.empty_case()
        second = workspace.from_public_data({})
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["revision"], 0)
        self.assertEqual(call(first, "money")["net_cents"], 0)
        for group in engine.GROUPS:
            self.assertEqual(first[group], [])

    def test_inline_records(self):
        data = {
            "question": "How much was paid?",
            "sources": [{"id": "S1", "text": "The report shows a $25 payment.",
                         "url": "https://example.org/report"}],
            "claims": [dict(id="C1", text="A payment was reported.", status="unconfirmed",
                            reason="One source", evidence=[dict(source="S1", quote="$25", locator="p. 1")])],
            "entities": [dict(id="A", kind="organization", name="Example A"),
                         dict(id="B", kind="organization", name="Example B")],
            "transactions": [dict(id="T1", source="S1", payer="A", payee="B",
                                  kind="other", cents=2500, date="2026-01-01")],
            "reviews": [dict(id="R1", source="S1", reviewer="Example", independent=False,
                             finding="Verify against original records")],
        }
        original = deepcopy(data)
        with patch("builtins.open", side_effect=AssertionError), \
                patch.object(Path, "open", side_effect=AssertionError), \
                patch("socket.socket", side_effect=AssertionError):
            case = workspace.from_public_data(data)
            self.assertEqual(call(case, "money")["net_cents"], 2500)
            self.assertEqual(call(case, "source", id="S1")["text"], data["sources"][0]["text"])
            self.assertEqual(call(case, "records", collection="claims")["total"], 1)
            self.assertEqual(call(case, "history")["total"], 2)
        self.assertEqual(data, original)
        data["sources"][0]["text"] = "Changed"
        self.assertNotEqual(case["sources"][0]["text"], "Changed")

    def test_posts(self):
        case = workspace.from_public_data({"posts": [POST]})
        self.assertEqual(call(case, "social_inventory")["captures_analyzed"], 1)
        self.assertEqual(social_import.extract(case)[0]["source_id"], "PublicPosts")

    def test_authorized_synthetic_manifests(self):
        # demo_sources() returns two synthetic blume-drive/1 manifests as inline source text.
        # The tool only needs the text and an ID. It never scans a file or device.
        sources = [dict(id=s["id"], text=s["text"]) for s in drive_evidence.demo_sources()]
        with patch.object(drive_evidence, "build", side_effect=AssertionError), \
                patch("builtins.open", side_effect=AssertionError):
            case = workspace.from_public_data({"sources": sources})
            self.assertEqual(call(case, "drive_inventory", source_id="D1")["total"], 1)
            delta = call(case, "drive_snapshot_delta", source_id="D1", source_b="D2")
            self.assertEqual(delta["records"][0]["status"], "content_changed")

    def test_invalid_data_never_loads_records(self):
        source = dict(id="S1", text="example")
        bad = [
            None, [], {"vault": "x"}, {"privacy": "private"}, {"id": "B1"}, {"history": []},
            workspace.empty_case(), {"schema": 1}, {"revision": 1}, {"mode": "offline"},
            {"posts": [dict(POST, visibility="private")]}, {"posts": [POST, POST]},
            {"sources": [dict(source, path="/private")]}, {"sources": [dict(source, url="file:///invalid")]},
            {"sources": [dict(source, url="https://example.org/?token=redacted")]},
            {"sources": [dict(source, sha256="0"*64)]}, {"sources": [source, source]},
            {"sources": [dict(source, text="x"*workspace.MAX_BYTES)]},
            {"sources": [dict(source, id=f"S{i}") for i in range(workspace.MAX_ROWS+1)]},
            {"sources": [dict(source, kind="public social records",
                              text=social_import.encode([dict(POST, visibility="private")]))]},
            {"sources": [source], "claims": [dict(id="C1", text="Claim", reason="sample",
                status="verified", evidence=[dict(source="S1", quote="missing", locator="p. 1")])]},
        ]
        for index, data in enumerate(bad):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "^Invalid public records"):
                workspace.from_public_data(data)


if __name__ == "__main__":
    unittest.main()
