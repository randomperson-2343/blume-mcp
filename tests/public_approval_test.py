"""Check every external call reaches a real local approval path without making requests."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit" / "scripts"))
import public_mcp as bridge
import job_tools


class ApprovalTest(unittest.TestCase):
    def test_desktop_cancel(self):
        spec = dict(resource="R071", term="example")
        values = dict(**spec, items=[spec], bill="119:hr:1", query="example",
                      package_id="BILLS-117hr1ih", cik="1", organization="Example", item_id=1,
                      start="2024-01-01", end="2024-03-01", index="CC-MAIN-2025-05",
                      url="https://example.org/", candidate="H0XX00000", cycle="2026",
                      committee="C00000000", post_uri=job_tools.social_routes._EXAMPLE)
        state = {"session":bridge.workspace.empty_case(), "ready":True, "initialized":True}
        dialogs = SimpleNamespace(askdirectory=Mock(return_value=""), asksaveasfilename=Mock(return_value=""))
        tk = SimpleNamespace(Tk=Mock(), filedialog=dialogs,
                             messagebox=SimpleNamespace(askyesno=Mock(return_value=False)))
        with patch.dict(os.environ, {k:"" for k in bridge.REMOTE}), \
             patch.dict(sys.modules, {"tkinter":tk}), \
             patch.object(bridge.collection, "collect") as collect, \
             patch.object(job_tools.jobs, "execute") as execute:
            for t in bridge.COLLECTION.values():
                if not t["annotations"]["openWorldHint"]:
                    continue
                with self.subTest(tool=t["name"]):
                    args = {k:values[k] for k in t["inputSchema"]["required"]}
                    req = dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=t["name"],arguments=args))
                    result = bridge.reply(req,state)["result"]
                    self.assertFalse(result["isError"])
                    self.assertEqual(json.loads(result["content"][0]["text"]), {"status":"cancelled"})
            self.assertEqual(dialogs.askdirectory.call_count,19)
            tk.messagebox.askyesno.assert_called_once()
            collect.assert_not_called()
            execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
