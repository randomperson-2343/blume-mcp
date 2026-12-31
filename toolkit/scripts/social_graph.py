"""Public-post relationships inside a single offline snapshot.

Links describe captured references between posts, never endorsement or causality.
A graph vertex is one capture key. Handles are scoped to the exact platform and
label. Anonymous posters are never joined, even if their labels match.
"""
from collections import Counter, defaultdict, deque
from datetime import datetime

SPECS = {
    "thread_index": ("Summarize observed threads, date ranges and disconnected reply roots by platform.", "", "platform"),
    "thread_tree": ("Reconstruct a thread’s reply forest and forum citation links. A quote is not a reply.", "platform thread", ""),
    "forum_backlinks": ("List incoming numbered forum citations and direct quotes of this post.", "key", ""),
    "thread_bridges": ("Locate explicit references between different discussion threads.", "", "platform"),
    "missing_references": ("Locate absent post keys, showing which records require follow-up.", "", "platform"),
    "reference_cycles": ("Identify circular references for manual review, including self-links.", "", ""),
    "reference_time_conflicts": ("Find references that appear to predate their targets, including edits.", "", ""),
    "reply_ancestors": ("Walk a reply's parent chain across threads to a root, gap or cycle.", "key", ""),
    "post_neighborhood": ("Count incoming and outgoing post relationships by kind and coverage.", "key", ""),
    "amplification_cascade": ("Follow captured reposts, quotes and forum references outward from one post.", "key", ""),
    "cascade_depths": ("Measure breadth, publication span and platform coverage at each shortest relay depth.", "key", ""),
    "relay_bottlenecks": ("Find links whose removal would disconnect part of the observed repost and quote graph.", "", ""),
    "amplification_lags": ("Measure time to the first observed relay on each platform from a selected post.", "key", ""),
    "platform_flows": ("Count cross-platform citation flows by relationship, separating replies from reposts.", "", ""),
    "common_sources": ("Find direct reference targets shared by two posts, including absent targets.", "key other", ""),
    "shared_amplifiers": ("Find platform-scoped public labels explicitly relaying both selected posts.", "key other", ""),
    "connection_path": ("Return a shortest undirected chain between two posts with actual reference direction.", "key other", ""),
    "reference_components": ("Summarize connected discussion groups and isolated posts across the collection.", "", ""),
    "repeat_interactions": ("Find repeated directed exchanges between distinct named public labels on one platform.", "", "platform"),
    "reciprocal_discussions": ("Identify named public labels replying to each other, with evidence both ways.", "", "platform"),
    "thread_participation": ("Measure thread participation by named label, keeping anonymous posts ungrouped by identity.", "platform thread", ""),
    "quoted_together": ("Find other sources quoted alongside this post and count co-citations.", "key", ""),
    "quote_concentration": ("Rank quoted posts by distinct citing captures and source records.", "", "platform"),
}
_ARGS = dict(key="p1", other="p2", platform="bluesky", thread="t1")
EXAMPLES = {name: {k: _ARGS[k] for k in spec[1].split()} for name, spec in SPECS.items()}
CITES = {"quote", "reference"}
RELAY = CITES | {"repost"}


def _label(p):
    """Only exact, non-anonymous, same-platform public labels may be grouped."""
    value = p["author"].strip()
    if p["platform"] in ("4chan", "4channel", "4chan.org", "4channel.org") or value.casefold() in {
        "", "anonymous", "anon", "deleted", "[deleted]", "unknown", "[removed]", "removed"
    }:
        return None
    return (p["platform"], value)


def _ref(p):
    return {k:p[k] for k in ("key", "source_id", "locator", "at", "platform")}


def _thread(p):
    return (p["platform"], p["thread"])


def _relations(p):
    # Keep multiple kinds, but deduplicate repeated mentions of the same key.
    for name, kind in (("reply_to", "reply"), ("quote_of", "quote"),
                       ("repost_of", "repost"), ("edit_of", "edit")):
        if p[name]:
            yield p[name], kind
    for target in dict.fromkeys(p["refs"]):
        if target and target != p["quote_of"]:
            yield target, "reference"


def _tree(group):
    keys = {p["key"] for p in group}
    children = defaultdict(list)
    queue = deque()
    for p in group:
        parent = p["reply_to"]
        if parent in keys:
            children[parent].append(p)
        else:
            queue.append((p, 0, "external_or_missing_parent" if parent else "root"))
    rows = []
    seen = set()
    while queue:
        p, level, status = queue.popleft()
        key = p["key"]
        seen.add(key)
        rows.append({**_ref(p), "parent":p["reply_to"], "depth_from_visible_root":level,
                     "direct_replies":len(children[key]), "status":status})
        queue.extend((q, level+1, "reply") for q in children[key])
    for p in group:
        if p["key"] not in seen:
            rows.append({**_ref(p), "parent":p["reply_to"], "depth_from_visible_root":None,
                         "status":"cycle_or_descendant"})
    # Forum >> references may have several targets. Retain those separately
    # instead of fabricating a single reply parent from the first citation.
    by_key = {p["key"]:p for p in group}
    for row in rows:
        p = by_key[row["key"]]
        refs = [v for v,kind in _relations(p) if kind in CITES]
        if refs:
            row.update(quoted_keys_sample=refs[:4], quoted_count=len(refs),
                       outside_or_missing=sum(v not in keys for v in refs))
        if p["platform"] in ("4chan","4channel","4chan.org","4channel.org") and not p["reply_to"]:
            row.update(status="no_explicit_reply_parent", depth_from_visible_root=None)
    return rows


def _cycles(out, inc):
    # Iterative two-pass strongly connected components, safe on long threads.
    seen = set()
    order = []
    for start in out:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(out[start]))]
        while stack:
            key, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                order.append(key)
            elif child in out and child not in seen:
                seen.add(child)
                stack.append((child, iter(out[child])))
    seen.clear()
    rows = []
    for start in reversed(order):
        if start in seen:
            continue
        seen.add(start)
        component = []
        todo = [start]
        while todo:
            k = todo.pop()
            component.append(k)
            for target in inc[k]:
                if target not in seen:
                    seen.add(target)
                    todo.append(target)
        if len(component) > 1 or start in out[start]:
            rows.append({"component_anchor":start, "size":len(component),
                         "key_sample":component[:5], "self_reference":len(component)==1})
    return rows


def _bridges(adj):
    """Low-link bridge detection on the undirected simple relay graph."""
    seen, low, parent = {}, {}, {}
    for start in adj:
        if start in seen:
            continue
        seen[start] = low[start] = len(seen)
        stack = [(start, iter(adj[start]))]
        while stack:
            k, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                if k in parent:
                    prev = parent[k]
                    if low[k] > seen[prev]:
                        yield prev, k
                    low[prev] = min(low[prev], low[k])
            elif child not in seen:
                seen[child] = low[child] = len(seen)
                parent[child] = k
                stack.append((child, iter(adj[child])))
            elif child != parent.get(k):
                low[k] = min(low[k], seen[child])


def _walk(start, adj, kinds=None):
    # Includes the start. Every subsequent item records only a shortest path.
    found = {start:(None, 0)}
    queue = deque([start])
    while queue:
        key = queue.popleft()
        for child, labels in adj[key].items():
            if child not in found and (kinds is None or labels & kinds):
                found[child] = key, found[key][1] + 1
                queue.append(child)
    return found


def _exchanges(name, posts, index, out):
    groups = defaultdict(list)
    for p in posts:
        label = _label(p)
        if not label:
            continue
        for target, kinds in out[p["key"]].items():
            if target not in index or not kinds - {"edit"}:
                continue
            peer = _label(index[target])
            if not peer or peer == label or peer[0] != label[0]:
                continue
            if name=="reciprocal_discussions" and "reply" not in kinds:
                continue
            groups[(label, peer)].append((p["key"], target))
    rows = []
    for (actor, target), pairs in groups.items():
        base = {"platform":actor[0], "label_a":actor[1], "label_b":target[1]}
        if name=="reciprocal_discussions":
            reverse = groups.get((target, actor))
            if actor < target and reverse:
                rows.append({**base, "a_to_b":len(pairs), "b_to_a":len(reverse),
                             "sample_a":pairs[0], "sample_b":reverse[0]})
        else:
            count = len({a for a,b in pairs})
            if count>1:
                rows.append({**base, "distinct_citing_captures":count, "first":pairs[0], "last":pairs[-1]})
    return rows


def _relays(name, key, index, inc):
    wave = _walk(key, inc, RELAY)
    if name=="amplification_cascade":
        return [{**_ref(index[k]), "relay_depth":depth, "via":prev,
                 "kind":sorted(inc[prev][k] & RELAY)} for k,(prev,depth) in wave.items() if prev]
    groups = defaultdict(list)
    for k, (prev, depth) in wave.items():
        if prev:
            groups[depth if name=="cascade_depths" else index[k]["platform"]].append(index[k])
    rows = []
    for group, events in groups.items():
        events.sort(key=lambda p:(p["at"],p["key"]))
        first = events[0]
        if name=="cascade_depths":
            rows.append({"depth":group, "captures":len(events), "first_key":first["key"],
                         "first_at":first["at"], "last_at":events[-1]["at"],
                         "platform_count":len({p["platform"] for p in events})})
        else:
            def time(p):
                return datetime.fromisoformat(p["at"].replace("Z","+00:00"))
            seconds = int((time(first)-time(index[key])).total_seconds())
            rows.append({**_ref(first), "delay_seconds":seconds, "time_conflict":seconds<0,
                         "relay_depth":wave[first["key"]][1], "observed_relays":len(events)})
    return rows


def run(name, args, posts, case):
    if name not in SPECS:
        raise ValueError("Unknown graph tool")
    posts = sorted(posts, key=lambda p:(p["at"],p["key"]))
    index = {p["key"]:p for p in posts}
    if len(index) != len(posts):
        raise ValueError("Ambiguous post keys")
    key, other = args.get("key"), args.get("other")
    for selected in (key, other):
        if selected is not None and selected not in index:
            raise ValueError("Unknown post key")
    if key and key==other:
        raise ValueError("Choose two different post keys")
    scope = [p for p in posts if "platform" not in args or p["platform"]==args["platform"]]
    if name=="thread_index":
        threads = defaultdict(list)
        for p in scope:
            if p["thread"]:
                threads[_thread(p)].append(p)
        rows = []
        for (platform, thread), group in threads.items():
            keys = {p["key"] for p in group}
            rows.append({"platform":platform, "thread":thread, "captures":len(group),
                         "first_key":group[0]["key"], "first_at":group[0]["at"], "last_at":group[-1]["at"],
                         "visible_reply_roots":sum(p["reply_to"] not in keys for p in group),
                         "external_or_missing_parents":sum(bool(p["reply_to"]) and p["reply_to"] not in keys for p in group)})
        return rows
    if name in ("thread_tree", "thread_participation"):
        group = [p for p in scope if p["thread"]==args["thread"]]
        if name=="thread_tree":
            return _tree(group)
        labels = defaultdict(list)
        for p in group:
            labels[_label(p)].append(p)
        return [{"label":label[1] if label else None, "captures":len(records),
                 "anonymous_or_unattributed":not label, "example_key":records[0]["key"],
                 "replies":sum(bool(p["reply_to"]) for p in records)} for label,records in labels.items()]

    out = {k:defaultdict(set) for k in index}
    inc = {k:defaultdict(set) for k in index}
    for p in posts:
        for target, kind in _relations(p):
            out[p["key"]][target].add(kind)
            if target in index:
                inc[target][p["key"]].add(kind)
    if name=="forum_backlinks":
        return [{**_ref(index[k]), "thread":index[k]["thread"], "kind":sorted(labels & CITES)}
                for k,labels in inc[key].items() if labels & CITES]
    if name=="missing_references":
        return [{**_ref(p), "missing":v, "kind":sorted(kinds)}
                for p in scope for v,kinds in out[p["key"]].items() if v not in index]
    if name=="thread_bridges":
        return [{**_ref(p), "thread":p["thread"], "target":v, "target_platform":index[v]["platform"],
                 "target_thread":index[v]["thread"], "kind":sorted(kinds)}
                for p in scope for v,kinds in out[p["key"]].items()
                if v in index and p["thread"] and index[v]["thread"] and _thread(index[v]) != _thread(p)]
    if name=="reference_cycles":
        return _cycles(out, inc)
    if name=="reference_time_conflicts":
        return [{**_ref(p), "target":v, "target_at":index[v]["at"], "kind":sorted(kinds)}
                for p in posts for v,kinds in out[p["key"]].items()
                if v in index and index[v]["at"] > p["at"]]
    if name=="reply_ancestors":
        seen, rows = set(), []
        while key:
            seen.add(key)
            parent = index[key]["reply_to"]
            state = ("root" if not parent else "cycle" if parent in seen else
                     "missing" if parent not in index else "captured")
            rows.append({**_ref(index[key]), "parent":parent, "state":state})
            if state != "captured":
                break
            key = parent
        return rows
    if name=="post_neighborhood":
        counts = Counter((direction, kind, k in index)
                         for direction,adj in (("incoming",inc),("outgoing",out))
                         for k,labels in adj[key].items() for kind in labels)
        return [{"direction":d,"kind":kind,"captured":known,"count":n} for (d,kind,known),n in sorted(counts.items())]
    if name in ("amplification_cascade", "cascade_depths", "amplification_lags"):
        return _relays(name, key, index, inc)
    if name=="platform_flows":
        flows = defaultdict(list)
        for p in posts:
            for target, kinds in out[p["key"]].items():
                if target not in index or p["platform"]==index[target]["platform"]:
                    continue
                for kind in sorted(kinds-{"edit"}):
                    flows[index[target]["platform"],p["platform"],kind].append((p["key"],target))
        return [{"source_platform":src,"citing_platform":dest,"kind":kind,"edges":len(pairs),
                 "distinct_citing_captures":len({k for k,v in pairs}),"example_citing_target":pairs[0]}
                for (src,dest,kind),pairs in flows.items()]
    if name=="common_sources":
        return [{"target":v, "captured":v in index, "a":sorted(out[key][v]),"b":sorted(out[other][v])}
                for v in sorted(out[key].keys() & out[other].keys())]
    if name=="shared_amplifiers":
        def labels(k):
            groups = defaultdict(list)
            for v,kinds in inc[k].items():
                label = _label(index[v])
                if label and kinds & RELAY:
                    groups[label].append(v)
            return groups
        a,b = labels(key),labels(other)
        return [{"platform":p, "label":actor, "a_example":a[p,actor][0], "b_example":b[p,actor][0],
                 "a_captures":len(a[p,actor]),"b_captures":len(b[p,actor])} for p,actor in sorted(a.keys()&b.keys())]
    if name in ("repeat_interactions","reciprocal_discussions"):
        return _exchanges(name, scope, index, out)
    if name=="quoted_together":
        groups = defaultdict(list)
        for v,labels in inc[key].items():
            if labels & CITES:
                for target,kinds in out[v].items():
                    if target != key and kinds & CITES:
                        groups[target].append(v)
        return [{"target":target,"captured":target in index,"together_count":len(items),
                 "examples":items[:3]} for target,items in groups.items()]
    if name=="quote_concentration":
        groups = defaultdict(list)
        for p in scope:
            for v,kinds in out[p["key"]].items():
                if kinds & CITES:
                    groups[v].append(p)
        return sorted([{"target":v,"captured":v in index,"citing_captures":len(group),
                        "distinct_source_records":len({p["source_id"] for p in group}),
                        "first_citing_key":group[0]["key"]} for v,group in groups.items()],
                      key=lambda r:(-r["citing_captures"],r["target"]))

    # Weak connectivity is for navigation only. Preserve actual directions on output.
    adj = {k:{} for k in index}
    for u in index:
        for v, kinds in out[u].items():
            if v in index and (name!="relay_bottlenecks" or kinds & RELAY):
                adj[u][v] = adj[v][u] = True
    def edge(u,v):
        allowed = RELAY if name=="relay_bottlenecks" else RELAY | {"reply","edit"}
        return {"a":u,"b":v,"a_to_b":sorted(out[u].get(v,set()) & allowed),
                "b_to_a":sorted(out[v].get(u,set()) & allowed)}
    if name=="relay_bottlenecks":
        return [edge(u,v) for u,v in _bridges(adj)]
    if name=="connection_path":
        path = _walk(key,adj)
        if other not in path:
            return []
        rows = []
        while other != key:
            prev, hop = path[other]
            rows.append({"hop":hop,**edge(prev,other)})
            other = prev
        return rows[::-1]
    if name=="reference_components":
        seen, rows = set(), []
        for first in index:
            if first not in seen:
                group = _walk(first,adj)
                seen.update(group)
                rows.append({"first_key":first,"captures":len(group),
                             "platform_count":len({index[x]["platform"] for x in group}),
                             "links":sum(len(inc[x]) for x in group),
                             "missing_edges":sum(v not in index for x in group for v in out[x])})
        return sorted(rows,key=lambda r:-r["captures"])
    raise ValueError("Unknown graph tool")
