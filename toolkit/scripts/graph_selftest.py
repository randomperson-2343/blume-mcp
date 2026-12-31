"""Synthetic checks for the offline post graph. No network access or vault."""
import json
import unittest
import social_graph as graph


def post(n, platform="bluesky", thread="t1", author="Alice", **links):
    p = dict(key="p"+str(n), platform=platform, thread=thread, author=author,
             post_id=str(n), text="sample", url="", at=f"2026-01-01T00:00:{n%60:02d}Z",
             captured="", source_id="S1", locator="row "+str(n), reply_to="",
             quote_of="", repost_of="", edit_of="", refs=[], links=[], media=[], tags=[], mentions=[])
    return {**p, **links}


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.posts = [
            post(1),
            post(2, author="Bob", reply_to="p1"),
            post(3, reply_to="p2"),
            post(4, author="Bob", quote_of="p1", refs=["p1","p3"]),
            post(5, "4chan", "a:57", "any label", refs=["p4","p1","p1","p3","missing"]),
            post(6, "4chan", "a:57", "", refs=["p5"], reply_to="p5"),
            post(7, "reddit", "t1", "Bob", repost_of="p6"),
            post(8, "forum", "beta", "", reply_to="p9"),
            post(9, "forum", "beta", "", reply_to="p8"),
            post(10, "forum", "beta", "", reply_to="absent"),
            post(11, "forum", "beta", "", reply_to="p8"),
            post(12, "forum", "beta", "", refs=["p12"]),
        ]

    def call(self,name,**args):
        return graph.run(name,args,self.posts,{})

    def test_all_examples(self):
        original = json.dumps(self.posts)
        self.assertEqual(set(graph.EXAMPLES), set(graph.SPECS))
        for name, spec in graph.SPECS.items():
            with self.subTest(name=name):
                self.assertEqual(set(spec[1].split()), set(graph.EXAMPLES[name]))
                rows=self.call(name, **graph.EXAMPLES[name])
                self.assertIsInstance(rows,list)
                self.assertTrue(all(isinstance(r,dict) for r in rows))
                json.dumps(rows, allow_nan=False)
        self.assertEqual(json.dumps(self.posts), original)

    def test_threads(self):
        index=self.call("thread_index",platform="bluesky")
        self.assertEqual(index[0]["captures"],4)
        tree=self.call("thread_tree",platform="forum",thread="beta")
        self.assertEqual(sum(p["status"]=="cycle_or_descendant" for p in tree),3)
        self.assertEqual(next(p["status"] for p in tree if p["key"]=="p10"),"external_or_missing_parent")
        self.assertEqual(self.call("reply_ancestors",key="p9")[-1]["state"],"cycle")
        self.assertEqual(self.call("reply_ancestors",key="p10")[-1]["state"],"missing")
        self.assertEqual(self.call("reply_ancestors",key="p3")[-1]["key"],"p1")
        self.assertEqual(len(self.call("thread_bridges",platform="4chan")),3)
        participants=self.call("thread_participation",platform="4chan",thread="a:57")
        self.assertEqual(len(participants),1)
        self.assertIsNone(participants[0]["label"])
        self.assertTrue(participants[0]["anonymous_or_unattributed"])

    def test_quality(self):
        self.assertEqual({p["missing"] for p in self.call("missing_references")},{"absent","missing"})
        self.assertEqual(sorted(p["size"] for p in self.call("reference_cycles")),[1,2])
        self.assertEqual([r["key"] for r in self.call("reference_time_conflicts")],["p8"])
        with self.assertRaises(ValueError):
            self.call("connection_path",key="p1",other="does_not_exist")
        with self.assertRaises(ValueError):
            self.call("connection_path",key="p1",other="p1")

    def test_traversal(self):
        self.assertEqual([r["captures"] for r in self.call("reference_components")],[7,3,1,1])
        self.assertEqual(self.call("connection_path",key="p1",other="p8"),[])
        path=self.call("connection_path",key="p1",other="p7")
        self.assertEqual([r["b"] for r in path],["p5","p6","p7"])
        self.assertEqual(path[1]["b_to_a"],["reference","reply"])
        self.assertEqual(path[1]["a_to_b"],[])
        self.assertEqual({frozenset([x["a"],x["b"]]) for x in self.call("relay_bottlenecks")},
                         {frozenset(["p5","p6"]),frozenset(["p6","p7"])})
        self.assertEqual([r["captures"] for r in self.call("cascade_depths",key="p1")],[2,1,1])
        self.assertEqual(len(self.call("amplification_cascade",key="p1")),4)
        row=next(r for r in self.call("amplification_lags",key="p1") if r["platform"]=="reddit")
        self.assertEqual(row["delay_seconds"],6)
        self.assertEqual(row["relay_depth"],3)
        self.assertEqual(sum(r["edges"] for r in self.call("platform_flows")),4)

    def test_citations(self):
        self.assertEqual([r["key"] for r in self.call("forum_backlinks",key="p1")],["p4","p5"])
        self.assertEqual(sum(r["count"] for r in self.call("post_neighborhood",key="p1")),3)
        self.assertEqual({p["target"] for p in self.call("common_sources",key="p4",other="p5")},{"p1","p3"})
        self.assertEqual(self.call("quote_concentration")[0]["citing_captures"],2)
        self.assertEqual(next(p for p in self.call("quoted_together",key="p1") if p["target"]=="p3")["together_count"],2)

    def test_labels(self):
        self.assertEqual([r["label"] for r in self.call("shared_amplifiers",key="p1",other="p3")],["Bob"])
        self.assertEqual([r["label_a"] for r in self.call("repeat_interactions")],["Bob"])
        self.assertEqual(len(self.call("reciprocal_discussions")),1)
        self.posts.extend([post(13, "other", author="Bob", quote_of="p3"),post(14,author="[deleted]",refs=["p1","p3"])])
        self.assertEqual(len(self.call("shared_amplifiers",key="p1",other="p3")),1)

    def test_forum_import(self):
        from social_import import convert
        raw = {"posts":[{"no":51,"resto":0,"time":1770000000,"name":"Unnamed","com":"sample"},
                        {"no":52,"resto":51,"time":1770000020,"com":"&gt;&gt;51<br>&gt;&gt;50"}]}
        self.posts = [dict(p, source_id="S1") for p in convert(json.dumps(raw).encode(), "4chan", "test")]
        tree = self.call("thread_tree", platform="4chan", thread="test:51")
        self.assertEqual(tree[-1]["quoted_count"],2)
        self.assertEqual(tree[-1]["outside_or_missing"],1)
        self.assertEqual(tree[-1]["parent"],"")
        self.assertEqual(self.call("forum_backlinks",key="4chan:test:51")[0]["key"],"4chan:test:52")
        self.assertEqual(self.call("missing_references")[0]["missing"],"4chan:test:50")
        self.assertFalse(any(p["author"] for p in self.posts))

    def test_long_chain(self):
        self.posts = [post(i, repost_of="p"+str(i-1) if i>1 else "") for i in range(1,5001)]
        self.assertEqual(len(self.call("relay_bottlenecks")),4999)
        self.assertEqual(self.call("reference_cycles"),[])
        self.posts[0]["repost_of"]="p5000"
        self.assertEqual(self.call("reference_cycles")[0]["size"],5000)
        self.assertEqual(self.call("relay_bottlenecks"),[])


if __name__=="__main__":
    unittest.main(verbosity=2)
