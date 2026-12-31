"""Synthetic content checks with no network or case access."""
import unittest
import social_content as c

DIGEST = "a"*64


def fixture():
    base = dict(key="p1",platform="bluesky",at="2026-01-01T12:00:00Z",source_id="S1",
                locator="post 1",url="https://b.example/one",media=[DIGEST],
                text='A sample source said "six words from the original statement" may cost $20.',
                tags=["#sample","#alpha"],links=["https://source.example/article?utm_medium=x&v=1"],
                mentions=["@Sample"],edit_of="")
    other = dict(base,key="p2", platform="4chan",at="2026-01-01T11:00:00Z",url="",
                 text="Ａ ｓａｍｐｌｅ report says six words from the original statement will cost $50.",
                 tags=["sample","beta"],links=["https://source.example/article?v=1",base["url"]],
                 mentions=[])
    newer = dict(base,key="p3",edit_of="p1",at="2026-01-02T12:00:00Z",
                 media=[],text="Update",tags=["alpha"])
    copy = dict(base,key="p4",at="2026-01-01T14:00:00Z",url="https://b.example/two",
                text=base["text"].upper(),links=["https://source.example/article?v=2"])
    return [base,other,newer,copy]


class TestContent(unittest.TestCase):
    def setUp(self):
        self.posts = fixture()

    def call(self,name,**kw):
        return c.run(name,{**c.EXAMPLES[name],**kw},self.posts,
                     {"sources":[{"id":"S2","file_sha256":DIGEST},{"id":"S3"}]})

    def test_phrase(self):
        self.assertEqual([r["key"] for r in self.call("phrase_origin")],["p2","p1"])
        self.assertEqual(len(self.call("phrase_context",platform="bluesky")),2)
        self.assertEqual(self.call("phrase_context",query=".*"),[])
        self.assertEqual(self.call("unicode_variants")[0]["key"],"p2")
        self.assertIn("source", [r["word"] for r in self.call("phrase_neighbors")])

    def test_copy_and_change(self):
        self.assertEqual(self.call("duplicate_text")[0]["posts"],2)
        self.assertEqual(self.call("similar_text")[0]["jaccard"],1)
        self.assertIn("p2",[r["key"] for r in self.call("shared_passages")])
        self.assertTrue(self.call("verify_quotations")[0]["normalized_match"])
        self.assertFalse(self.call("verify_quotations",other="p3")[0]["normalized_match"])
        self.assertTrue(self.call("compare_wording",other="p1")[0]["identical"])
        self.assertFalse(self.call("compare_wording")[0]["identical"])
        self.assertEqual([r["token"] for r in self.call("numeric_changes")],["$20","$50"])
        self.assertEqual([r["token"] for r in self.call("qualifier_changes")],["may","will"])

    def test_edits(self):
        self.assertEqual(self.call("edit_chain",key="p3")[-1]["status"],"no_earlier_link")
        self.assertEqual(self.call("edit_attachments",key="p3")[0]["removed"],1)
        self.posts[0]["edit_of"]="p3"
        self.assertEqual(self.call("edit_chain")[-1]["status"],"cycle")
        self.posts[0]["edit_of"]="missing"
        self.assertEqual(self.call("edit_chain")[-1]["status"],"missing")

    def test_targets(self):
        self.assertEqual(self.call("link_reuse")[0]["posts"],3)
        self.assertEqual(self.call("domain_summary")[0]["targets"],2)
        self.assertEqual(self.call("post_citations")[0]["key"],"p2")
        self.assertEqual(self.call("post_citations",key="p2"),[])
        self.assertEqual(self.call("media_reuse")[0]["posts"],3)
        self.assertEqual([r["key"] for r in self.call("caption_variants")],["p2"])
        self.assertEqual(self.call("media_sources"),[{"source_id":"S2","sha256":DIGEST}])

    def test_forum_anchors(self):
        thread = "https://boards.4chan.org/g/thread/120"
        self.posts[0]["url"] = thread+"#p120"
        self.posts[1]["links"] = [thread+"#p121"]
        self.assertEqual(self.call("post_citations"),[])
        self.posts[1]["links"] += [thread+"#p120"]
        self.assertEqual(self.call("post_citations")[0]["key"],"p2")
        self.posts[0]["url"] = "https://x.com/i/status/100"
        self.posts[1]["links"] = ["https://twitter.com/Example/status/100?s=46"]
        self.assertEqual(self.call("post_citations")[0]["key"],"p2")

    def test_labels(self):
        self.assertEqual(len(self.call("tag_contexts",query="#Sample")),3)
        self.assertEqual(self.call("co_tags")[0],{"tag":"alpha","posts":2,"example":"p1"})
        self.assertEqual(len(self.call("mention_context")),3)
        self.assertEqual([r["token"] for r in self.call("tag_changes")],["alpha","beta"])


if __name__=="__main__":
    unittest.main(verbosity=2)
