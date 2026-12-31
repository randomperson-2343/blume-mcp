"""Public document indexes and local, citation-backed comparisons for Watch."""

from datetime import date, datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode, urlsplit

HOSTS = {
    "www.cia.gov", "archive.org", "nsarchive.gwu.edu", "www.gov.uk",
    "www.federalregister.gov", "bills-api.parliament.uk",
}
HINTS = {
    "cia": "CIA title in the Internet Archive mirror (Cuba) or featured for the CIA Reading Room",
    "archives": "National Security Archive topic (Cuba) or UK Defence disclosures (uk Iraq)",
    "history": "US Federal Register topic (import duties) or UK Parliament bills (bills trade)",
}
_READING_ROOM = "https://www.cia.gov/readingroom/"
_REGISTER = "https://www.federalregister.gov"


def validate(category, query):
    if (not isinstance(category, str) or category not in HINTS or not isinstance(query, str)
            or not re.fullmatch(r"[\w .,‘’'&-]{1,100}", query)
            or re.search(r"\bwww\.|\.\.", query, re.I)
            or not any(c.isalnum() for c in query)):
        raise ValueError("Choose a short public topic using words or numbers")
    prefix = {"history": "bills", "archives": "uk"}.get(category)
    key, _, term = query.strip().partition(" ")
    if key.casefold() == prefix and not any(c.isalnum() for c in term):
        raise ValueError("Add a subject after the source name")


def _text(value, size):
    if isinstance(value, list):
        value = " ".join(x for x in value if isinstance(x, str))
    return " ".join(value.split())[:size] if isinstance(value, str) else ""


def _day(value):
    if isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}(?:$|T)", value):
        try:
            if len(value) > 10:
                # UK Parliament sometimes supplies seven fractional digits.
                stamp = re.sub(r"(\.\d{6})\d+", r"\1", value)
                datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            pass
    return ""


def _record(key, title, url, when, summary, source, grade="official"):
    item = dict(id=_text(key, 300), title=_text(title, 300), url=url, date=_day(when),
                summary=_text(summary, 1800), source=source, grade=grade)
    if not item["id"] or not item["title"] or len(url) > 2048:
        raise ValueError("Invalid document metadata")
    return item


def _json(get, endpoint, params, *path):
    value = json.loads(get(endpoint + "?" + urlencode(params)))
    for key in path:
        value = value[key]
    if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
        raise ValueError("Invalid document list")
    return value


class _Index(HTMLParser):
    """Only accept collection slugs or numeric article identifiers, never external links."""

    def __init__(self, cia):
        super().__init__()
        self.cia = cia
        self.pattern = re.compile(r"/readingroom/collection/[a-zA-Z0-9_-]{1,200}"
                                  if cia else r"/node/[0-9]{1,12}")
        self.links = {}
        self.href = self.previous = ""
        self.parts = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a":
            href = fields.get("href") or ""
            if self.pattern.fullmatch(href) and href not in self.links:
                self.href, self.parts = href, []
        elif tag == "div" and not self.cia:
            classes = (fields.get("class") or "").split()
            if "views-row" in classes:
                self.previous = ""
            if "views-field-search-api-excerpt" in classes and self.previous:
                self.parts = []

    def handle_data(self, text):
        if self.parts is not None:
            self.parts.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            title = _text(self.parts, 300)
            if self.cia and title.casefold() in {"here", "more", "read more"}:
                title = self.href.split("/")[-1].replace("-", " ").title()
            if title and len(self.links) < 100:
                self.links[self.href] = [title, ""]
                self.previous = self.href
            self.parts, self.href = None, ""
        elif tag == "div" and self.previous and self.parts is not None and not self.href:
            self.links[self.previous][1] = _text(self.parts, 1800)
            self.previous, self.parts = "", None


def _index(get, url, cia=False):
    page = get(url).decode("utf-8")
    parser = _Index(cia)
    parser.feed(page)
    parser.close()
    if not parser.links and (cia or not re.search(r'view-summary-highlight">0</span>\s*results', page)):
        raise ValueError("Archive index unavailable")
    if cia:
        # The landing page is the official index. The collection subpages can redirect.
        return [_record("cia:" + path, title, _READING_ROOM, "", "Featured collection",
                        "CIA Reading Room") for path, (title, _) in parser.links.items()]
    return [_record("nsa:" + path, title, "https://nsarchive.gwu.edu" + path, "", excerpt,
                    "National Security Archive (GWU)", "reported")
            for path, (title, excerpt) in parser.links.items()]


def _cia(get, query):
    if query.casefold() == "featured":
        return _index(get, _READING_ROOM, cia=True)
    docs = _json(get, "https://archive.org/advancedsearch.php", {
        "q": f'collection:cia-collection AND title:"{query}"',
        "fl[]": "identifier,title,date", "rows": 20, "output": "json",
        "sort[]": "addeddate desc",
    }, "response", "docs")
    results = []
    for doc in docs[:20]:
        key = doc["identifier"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,198}", key):
            raise ValueError("Invalid archive identifier")
        results.append(_record("ia:" + key, doc["title"], "https://archive.org/details/" + key,
                               doc.get("date"), key, "Internet Archive CIA collection", "unverified"))
    return results


def _archives(get, query):
    if not query.casefold().startswith("uk "):
        return _index(get, "https://nsarchive.gwu.edu/search?" + urlencode({
            "s": query, "type[briefing_book]": "briefing_book",
        }))
    docs = _json(get, "https://www.gov.uk/api/search.json", {
        "q": query[3:].strip(), "filter_organisations": "ministry-of-defence",
        "filter_format": "foi_release", "count": 60, "order": "-public_timestamp",
    }, "results")
    results = []
    for doc in docs[:60]:
        path = doc["link"]
        if not re.fullmatch(r"/government/publications/[a-z0-9_-]+", path):
            raise ValueError("Invalid disclosure link")
        results.append(_record("mod:" + path, doc["title"], "https://www.gov.uk" + path,
                               doc.get("public_timestamp"), doc.get("description"),
                               "UK Ministry of Defence FOI releases"))
    return results


def _bills(get, query):
    bills = _json(get, "https://bills-api.parliament.uk/api/v1/Bills", {
        "SearchTerm": query, "SortOrder": "DateUpdatedDescending", "Take": 100,
    }, "items")
    records = []
    for bill in bills[:100]:
        key = str(bill["billId"])
        if not re.fullmatch(r"[0-9]{1,12}", key):
            raise ValueError("Invalid bill identifier")
        stage = (bill.get("currentStage") or {}).get("description", "")
        if bill.get("isAct"):
            stage = "Act"
        elif bill.get("billWithdrawn"):
            stage = "Withdrawn"
        elif bill.get("isDefeated"):
            stage = "Defeated"
        records.append(_record("bill:" + key, bill["shortTitle"],
                               "https://bills.parliament.uk/bills/" + key,
                               bill.get("lastUpdate"), stage, "UK Parliament (last update)"))
    return records


def _register(get, query):
    # Keep new notices and a separate sample of older records, even for busy topics.
    rows = {}
    for older in (False, True):
        params = {"conditions[term]": f'"{query}"', "order": "newest", "per_page": 15}
        if older:
            params["conditions[publication_date][lte]"] = f"{date.today().year - 5}-01-01"
            params["order"] = "relevance"
        for doc in _json(get, _REGISTER + "/api/v1/documents.json", params, "results")[:15]:
            key, url = doc["document_number"], doc["html_url"]
            if not url.startswith(_REGISTER + "/documents/") or not key:
                raise ValueError("Invalid register citation")
            rows[key] = _record("fr:" + key, doc["title"], url, doc["publication_date"],
                                doc.get("abstract"), "US Federal Register")
    return list(rows.values())


def fetch(category, query, get):
    validate(category, query)
    query = query.strip()
    if category == "cia":
        return _cia(get, query)
    if category == "archives":
        return _archives(get, query)
    if query.casefold().startswith("bills "):
        return _bills(get, query[6:].strip())
    return _register(get, query)


# Boilerplate and identifiers are poor evidence of an analogy across sources.
_STOP = set("""
about above across after against agency along also amended among and any are around
been before being below between bill bills both can central certain chapter comments
concerning congress current date department document documents during each federal for
from further government has have house how information into its law legislation made
may more new notice official only order other our page part proposed public published
register regarding related relating release report request review rule rules said
section shall should state states such than that the their them then there these they
this those through time title under united update upon use was were what when where
which who will with would year years final action issued hereby process reading stage
commons lords parliament following pursuant general second first third includes act
rdp cia internet archive collection https www com gov last per
foi mod responses response number released week commencing since service services
determination investigation products administrative results determines provided
republic representative made process relevant concerning respect related matter
please see office additional only relevant standard found including based effective
january february march april june july august september october november december
""".split())


def _tokens(text):
    return [w for w in re.findall(r"[^\W\d_]{3,}", text.casefold()) if w not in _STOP]


def _features(row):
    title, summary = _text(row.get("title"), 300), _text(row.get("summary"), 1800)
    # Preserve original ordering so title terms come first in the explanation.
    words = list(dict.fromkeys(_tokens(title + " " + summary)))
    return title, summary, words, set(_tokens(title))


def _excerpt(title, summary, terms):
    text = (title + " " + summary).strip()
    if len(text) <= 280:
        return text
    # Quote the passage that actually contains the most shared terms.
    offsets = [0] + list(range(160, len(text), 160))
    start = max(offsets, key=lambda i: len(terms.intersection(_tokens(text[i:i+276]))))
    return ("… " if start else "") + text[start:start+276] + (" …" if start+276 < len(text) else "")


def _link(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        return False
    try:
        target = urlsplit(value)
        return target.scheme in ("https", "http") and target.hostname and target.username is None
    except ValueError:
        return False


def parallels(current, records, limit=3):
    """Rank strictly earlier records using title-weighted term overlap, without a network call."""
    when = _day(current.get("date"))
    if not when or limit < 1:
        return []
    title, summary, words, heading = _features(current)
    vocabulary = set(words)
    if len(vocabulary) < 2:
        return []
    matches = []
    for row in records:
        day, url = _day(row.get("date")), row.get("url")
        if (not day or day >= when or not _link(url) or url == current.get("url")
                or (row.get("id") and row["id"] == current.get("id"))):
            continue
        other, detail, former, headline = _features(row)
        shared = vocabulary.intersection(former)
        if (not other or len(shared) < 2 or not shared.intersection(heading | headline)
                or set(former) == vocabulary):
            continue
        # Weighted Dice coefficient. Shared title words get a second vote.
        score = 2 * (len(shared) + len(heading & headline)) / (
            len(words) + len(former) + len(heading) + len(headline))
        if score < 0.1:
            continue
        matches.append((score, day, url, row, shared, other, detail, former, headline))
    matches.sort(key=lambda item: (-item[0], item[1], item[2]))
    # If the closest hits are all recent, reserve a slot for an older comparison
    # of comparable strength. A close date alone cannot qualify a record.
    if len(matches) > limit and limit > 1:
        cutoff = date.fromisoformat(when).toordinal() - 5 * 365
        historical = next((m for m in matches if date.fromisoformat(m[1]).toordinal() <= cutoff), None)
        if historical and historical not in matches[:limit] and historical[0] >= matches[limit-1][0] / 2:
            matches.insert(limit-1, historical)
    result, seen = [], set()
    for score, day, url, row, shared, other, detail, former, headline in matches:
        if url in seen:
            continue
        seen.add(url)
        terms = sorted(shared, key=lambda w: (w not in heading, w not in headline, w))[:8]
        result.append(dict(
            title=other, url=url, date=day, source=_text(row.get("source"), 160),
            grade=row.get("grade", "unverified"), shared_terms=terms,
            differences={"current_only": [w for w in words if w not in shared][:6],
                         "earlier_only": [w for w in former if w not in shared][:6]},
            current_excerpt=_excerpt(title, summary, set(terms)),
            earlier_excerpt=_excerpt(other, detail, set(terms)), score=round(score, 4),
            limit="Word overlap only. Dates can reflect publication or updates. "
                  "Different wording cannot establish facts, causation or likely outcomes.",
        ))
        if len(result) >= limit:
            break
    return result
