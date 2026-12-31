"""Read-only content comparisons on normalized, operator-imported social captures."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
import re
from unicodedata import normalize
from urllib.parse import urlsplit

# Filters apply only to the search pool, never to the named anchor post.
SPECS = {
    "phrase_origin": ("Earliest observed normalized phrase per platform, including ties. Coverage is partial.", "query", "platform"),
    "phrase_context": ("Read normalized phrase context and non-overlapping hit counts per post.", "query", "platform"),
    "phrase_neighbors": ("Rank nearby words within 6 tokens of each literal normalized phrase.", "query", "platform"),
    "duplicate_text": ("Group whole posts identical after case, whitespace and Unicode normalization.", "", "platform"),
    "similar_text": ("Rank other posts by unique word overlap with a post. No semantic or copying verdict.", "key", "platform"),
    "shared_passages": ("Find common six-word sequences in other posts and show the first matched passage.", "key", "platform"),
    "compare_wording": ("Isolate changed text between two posts using exact common prefix and suffix.", "key other", ""),
    "verify_quotations": ("Locate double-quoted excerpts of up to 1,000 characters on one line in another normalized post.", "key other", ""),
    "edit_chain": ("Walk declared edit predecessors backward and report missing captures or cycles.", "key", ""),
    "edit_attachments": ("Inventory changes to links, media, tags and mentions across declared edit steps.", "key", ""),
    "numeric_changes": ("Compare written numeric tokens, percentages and currency markers with multiplicity.", "key other", ""),
    "qualifier_changes": ("Highlight English negation or certainty cues added or removed. Review context manually.", "key other", ""),
    "link_reuse": ("Group repeated link targets across captures, ignoring selected tracking fields but preserving post anchors.", "", "platform"),
    "domain_summary": ("Count unique link targets, post citations and platforms by exact host.", "", "platform"),
    "post_citations": ("Find imported posts with a structured link to the selected post URL, including tracked variants.", "key", "platform"),
    "media_reuse": ("Group captures by exact recorded attachment digest with cross-platform counts.", "", "platform"),
    "caption_variants": ("Find different post wording around identical attachment hashes relative to the selected post.", "key", "platform"),
    "media_sources": ("Match recorded attachment hashes to imported original file digests and source IDs.", "key", ""),
    "tag_contexts": ("Find posts using a specific imported hashtag and show wording samples.", "query", "platform"),
    "tag_changes": ("Compare additions and removals of hashtag labels across any two posts.", "key other", ""),
    "co_tags": ("Rank hashtags appearing alongside a specific tag, once per capture.", "query", "platform"),
    "mention_context": ("Find explicit imported mention labels with platform and context. No account resolution.", "query", "platform"),
    "unicode_variants": ("Find posts where a query matches only after Unicode compatibility normalization.", "query", "platform"),
}
_EXAMPLE = {"key": "p1", "other": "p2", "query": "sample"}
EXAMPLES = {k: {p: _EXAMPLE[p] for p in spec[1].split()} for k, spec in SPECS.items()}

def _norm(s):
    return " ".join(normalize("NFKC", s).casefold().split())

def _clip(s, n=175):
    return s if len(s) <= n else s[:n] + "…"

def _ref(p):
    return {k: p[k] for k in ("key", "platform", "at", "source_id", "locator")}

def _digest(text):
    return sha256(text.encode("utf-8")).hexdigest()

def _tokens(text):
    return re.findall(r"\w+", _norm(text))

def _context(text, i, n):
    return ("…" if i > 64 else "") + _clip(text[max(0, i-64):], min(320, n+128))

_TRACKING = {"utm_source", "utm_campaign", "utm_medium", "utm_content", "utm_term", "gclid", "fbclid"}

def _target(url):
    """Comparison key only. Never fetch or send these URLs."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if not host or parsed.scheme not in ("https", "http") or parsed.username is not None:
            return None
        parts = [s for s in parsed.query.split("&") if s.partition("=")[0].lower() not in _TRACKING]
        # A forum fragment may identify an individual post, e.g. #p124.
        return (host, parsed.scheme, parsed.port, parsed.path or "/", "&".join(parts), parsed.fragment)
    except ValueError:
        return None

def _targets(p):
    return {v for v in map(_target, p["links"]) if v}

def _citation(v):
    # Public X and Twitter status links can differ in handle and tracking suffix.
    if v and v[0] in {"x.com","twitter.com","www.x.com","www.twitter.com","mobile.twitter.com"}:
        m = re.fullmatch(r"/(?:[A-Za-z0-9_]+|i/web)/status/([0-9]{1,24})/?",v[3])
        if m:
            return ("x_status",m[1])
    return v

def _labels(p, field="tags"):
    mark = "#" if field == "tags" else "@"
    return {v for label in p[field] if (v := _norm(label).removeprefix(mark))}

def _ranking(counts, examples, label):
    return [{label: _clip(t, 100), "posts": count, "example": examples[t]}
            for t, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]

def _where(name, pool, query):
    rows, counts, examples = [], Counter(), {}
    first = {}
    q = _norm(query)
    if not q:
        raise ValueError("Missing search phrase")
    for p in pool:
        s = _norm(p["text"])
        i = s.find(q)
        if i < 0:
            continue
        if name == "phrase_neighbors":
            # Index once. Never manufacture a word by cutting through a token.
            tokens = list(re.finditer(r"\w+",s))
            ends = [t.end() for t in tokens]
            starts = [t.start() for t in tokens]
            nearby = set()
            last = None
            while i >= 0:
                a = bisect_right(ends,i)
                b = bisect_left(starts,i+len(q))
                if (a,b) != last:
                    nearby.update(t.group() for t in tokens[max(a-6,0):a]+tokens[b:b+6])
                    last = (a,b)
                i = s.find(q, i+len(q))
            for word in nearby - set(_tokens(q)):
                counts[word] += 1
                examples.setdefault(word, p["key"])
            continue
        if name == "unicode_variants":
            simple = " ".join(p["text"].casefold().split())
            if " ".join(query.casefold().split()) in simple:
                continue
        if name == "phrase_origin":
            first[p["platform"]] = min(first.get(p["platform"], p["at"]), p["at"])
        rows.append({**_ref(p), "normalized_context": _context(s,i,len(q)), "hits": s.count(q)})
    if name == "phrase_neighbors":
        return _ranking(counts, examples, "word")
    if name == "phrase_origin":
        rows = [r for r in rows if r["at"] == first[r["platform"]]]
    return sorted(rows, key=lambda r: (r["at"], r["key"]))

def _groups(name, pool):
    index = defaultdict(list)
    for p in pool:
        if name == "link_reuse":
            keys = _targets(p)
        elif name == "media_reuse":
            keys = set(p["media"])
        else:
            s = _norm(p["text"])
            keys = [_digest(s)] if s else []
        for v in keys:
            index[v].append(p)
    rows = []
    for v, matched in index.items():
        if len(matched) < 2:
            continue
        platforms = sorted({p["platform"] for p in matched})
        item = {"posts":len(matched), "platforms":platforms[:4], "platform_count":len(platforms),
                "example_keys":[p["key"] for p in matched[:4]]}
        if name == "link_reuse":
            item.update(host=_clip(v[0],100), path=_clip(v[3],100), anchor=_clip(v[5],60), target_id=_digest(repr(v)))
        elif name == "media_reuse":
            item["sha256"] = v
        else:
            item.update(normalized_sha256=v, sample=_clip(matched[0]["text"],100))
        rows.append(item)
    return sorted(rows, key=lambda r: (-r["platform_count"], -r["posts"], str(r)))

def _shingles(text):
    tokens = _tokens(text)
    for i in range(len(tokens)-5):
        yield tuple(tokens[i:i+6])

def _overlap(name, pool, anchor):
    rows = []
    if name == "similar_text":
        extract = lambda s: set(_tokens(s))
    else:
        extract = lambda s: set(_shingles(s))
    base = extract(anchor["text"])
    if not base:
        return []
    for p in pool:
        if anchor["key"] == p["key"]:
            continue
        other = extract(p["text"])
        shared = base & other
        if not shared:
            continue
        row = {**_ref(p), "shared":len(shared)}
        if name == "similar_text":
            row["jaccard"] = round(len(shared)/(len(base)+len(other)-len(shared)),5)
            row["sample_terms"] = [_clip(v, 45) for v in sorted(shared)[:4]]
        else:
            row["sample"] = _clip(" ".join(next(t for t in _shingles(p["text"]) if t in shared)))
        rows.append(row)
    return sorted(rows, key=lambda r: (-r.get("jaccard",0), -r["shared"], r["key"]))

_NUMBERS = re.compile(r"(?<!\w)[+\-−]?[$€£¥]?\d+(?:[.,]\d+)*%?")
_CUES = set("not never no without cannot none doubt uncertain unclear possibly possible alleged allegedly "
            "might may could should would must will confirmed definitely proven reportedly likely unlikely".split())
_QUOTES = re.compile(r'"([^"\n]{1,1000})"|“([^”\n]{1,1000})”')

def _pair(name, a, b):
    left, right = a["text"], b["text"]
    if name == "compare_wording":
        start = end = 0
        length = min(len(left),len(right))
        while start < length and left[start] == right[start]:
            start += 1
        while end < length-start and left[-end-1] == right[-end-1]:
            end += 1
        return [{"identical": left==right, "start":start, "a_end_exclusive":len(left)-end,
                 "b_end_exclusive":len(right)-end, "a_sample": _clip(left[start:len(left)-end]),
                 "b_sample":_clip(right[start:len(right)-end])}]
    if name == "verify_quotations":
        source = _norm(right)
        rows = []
        for m in _QUOTES.finditer(left):
            quote = _norm(m[1] or m[2])
            if not quote:
                continue
            i = source.find(quote)
            rows.append({"quote_offset":m.start(), "excerpt":_clip(quote), "normalized_match":i>=0,
                         "target_context":_context(source,i,len(quote)) if i>=0 else None})
        return rows
    if name == "numeric_changes":
        before, after = (Counter(_NUMBERS.findall(s)) for s in (left,right))
    elif name == "qualifier_changes":
        before, after = (Counter(w for w in _tokens(s) if w in _CUES) for s in (left,right))
    else:
        before, after = (Counter(_labels(p)) for p in (a,b))
    return [{"token":_clip(w), "before":before[w], "after":after[w]}
            for w in sorted(before.keys()|after.keys()) if before[w]!=after[w]]

def _edits(name, by_key, post):
    rows, seen = [], set()
    while True:
        k = post["key"]
        seen.add(k)
        prev = post["edit_of"]
        status = ("no_earlier_link" if not prev else "cycle" if prev in seen else
                  "missing" if prev not in by_key else "linked")
        if name == "edit_chain":
            rows.append({**_ref(post), "previous":prev, "status":status,
                         "text_sha256":_digest(post["text"])})
        elif status == "linked":
            for field in ("links", "media", "tags", "mentions"):
                before, after = set(by_key[prev][field]), set(post[field])
                if before != after:
                    rows.append({"previous":prev, "key":k, "field":field, "added":len(after-before),
                                 "removed":len(before-after), "sample_added":[_clip(x,95) for x in sorted(after-before)[:2]],
                                 "sample_removed":[_clip(x,95) for x in sorted(before-after)[:2]]})
        elif status != "no_earlier_link":
            rows.append({"key":k,"previous":prev,"status":status})
        if status != "linked":
            return rows
        post = by_key[prev]

def run(name, args, posts, case):
    if name not in SPECS:
        raise ValueError("Unknown content tool")
    by_key = {p["key"]:p for p in posts}
    pool = [p for p in posts if "platform" not in args or p["platform"] == args["platform"].lower()]
    a = by_key[args["key"]] if "key" in args else None
    if name.startswith("phrase_") or name == "unicode_variants":
        return _where(name, pool, args["query"])
    if name in ("duplicate_text", "media_reuse", "link_reuse"):
        return _groups(name,pool)
    if name in ("similar_text", "shared_passages"):
        return _overlap(name, pool, a)
    if name.startswith("edit_"):
        return _edits(name,by_key,a)
    if "other" in args:
        return _pair(name,a,by_key[args["other"]])
    if name == "domain_summary":
        targets, platforms = defaultdict(set), defaultdict(set)
        counts = Counter()
        for p in pool:
            urls = _targets(p)
            for url in urls:
                targets[url[0]].add(url)
                platforms[url[0]].add(p["platform"])
            counts.update({v[0] for v in urls})
        return [{"host":_clip(h,253), "posts":counts[h], "targets":len(targets[h]),
                 "platform_count":len(platforms[h])} for h in sorted(counts, key=lambda x:(-counts[x],x))]
    if name == "post_citations":
        url = _citation(_target(a["url"]))
        return [_ref(p) for p in pool if p["key"]!=a["key"] and url and url in map(_citation,_targets(p))]
    if name == "caption_variants":
        rows, caption, media = [], _norm(a["text"]), set(a["media"])
        for p in pool:
            shared = media.intersection(p["media"])
            if shared and _norm(p["text"]) != caption:
                rows.append({**_ref(p), "hashes":sorted(shared)[:3],"sample":_clip(p["text"])})
        return rows
    if name == "media_sources":
        hashes = set(a["media"])
        return [{"source_id":s["id"],"sha256":s["file_sha256"]} for s in case["sources"]
                if s.get("file_sha256") in hashes]
    field = "mentions" if name == "mention_context" else "tags"
    term = _norm(args["query"]).removeprefix("@" if field=="mentions" else "#")
    rows, counts, examples = [], Counter(), {}
    for p in pool:
        labels = _labels(p,field)
        if term not in labels:
            continue
        if name == "co_tags":
            for label in labels - {term}:
                counts[label] += 1
                examples.setdefault(label,p["key"])
        else:
            rows.append({**_ref(p),"sample":_clip(p["text"])})
    return _ranking(counts,examples,"tag") if name == "co_tags" else rows
