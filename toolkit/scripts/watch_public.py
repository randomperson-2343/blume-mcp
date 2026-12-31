"""Local Watch sources. Only the caller may make the single approved HTTPS request."""
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import re
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

HOSTS = {"api.weather.gov", "news.google.com", "raw.githubusercontent.com"}
HINTS = {
    "cyber": "Incident headlines (all or a topic like hospitals), or CISA advisories (kev or kev Microsoft)",
    "world": "Public news topic, such as Ukraine, trade tariffs or peace talks",
    "local": "Town name for news, or US state or county code for weather alerts",
}
_KEV = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
_WEATHER = "https://api.weather.gov/alerts/"
_NEWS = "https://news.google.com/rss/search?"
_AREAS = set(("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE "
              "NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI "
              "FM MH PW").split())
_INCIDENTS = re.compile(
    r"\b(?:ransomware|cyber[ -]?(?:attacks?|incidents?)|data (?:breach(?:es)?|leaks?)|"
    r"breached|hacked|security (?:incident|breach)|stolen data)\b", re.I)
_STOP = {"a", "an", "and", "in", "on", "or", "the", "to", "of", "for", "with", "at"}


def _require(ok):
    if not ok:
        raise ValueError("Unexpected public feed format. Try again later.")


def validate(category, query):
    if (not isinstance(category, str) or category not in HINTS
            or not isinstance(query, str) or len(query) > 120
            or not query.isprintable() or not any(ch.isalpha() for ch in query)
            or not all(ch.isalnum() or ch in " .,'&-’" for ch in query)
            or re.search(r"\bwww\.|\.\.", query, re.I)):
        raise ValueError("Use a short public topic or location without URLs or private details.")
    if category == "local":
        code = query.strip().upper()
        if (re.fullmatch(r"[A-Z]{2}", code) and code not in _AREAS or
                re.fullmatch(r"[A-Z]{3}[0-9]{3}", code) and
                (code[:2] not in _AREAS or code[2] not in "CZ")):
            raise ValueError("Check the US state, county or forecast zone code.")


def _clean(value, limit=300):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:limit]


def _instant(value):
    _require(isinstance(value, str))
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    _require(stamp.tzinfo is not None)
    return stamp.astimezone(timezone.utc).isoformat()


def _terms(value):
    return [token for token in re.findall(r"[^\W_]+", value.casefold()) if token not in _STOP]


def _matches(query, text):
    words = _terms(text)
    # Accept simple singular/plural variants but never an arbitrary substring.
    return all(any(token == word or token + "s" == word or word + "s" == token for word in words)
               for token in query)


def _news(category, query, get):
    if category == "cyber":
        if query.casefold() == "all":
            query = ""
        search = query + ' ("cyberattack" OR "data breach" OR ransomware)'
    elif category == "local":
        search = query + " -obituary -obituaries"
    else:
        search = query
    url = _NEWS + urlencode(dict(q=search.strip() + " when:7d", hl="en-US", gl="US", ceid="US:en"))
    raw = get(url).decode("utf-8-sig")
    _require("<!DOCTYPE" not in raw and "<!ENTITY" not in raw and "\x00" not in raw)
    try:
        rss = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Invalid news feed.") from exc
    _require(rss.tag == "rss" and rss.find("channel") is not None)
    words = _terms(query)
    if category == "local" and len(words) > 1 and words[-1].upper() in _AREAS:
        words.pop()  # City headlines often omit the state. Search still includes it.
    items = rss.findall("./channel/item")
    rows = []
    valid = 0
    for item in items:
        link = item.findtext("link") or ""
        if not re.fullmatch(r"https://news\.google\.com/rss/articles/[A-Za-z0-9_=-]+(?:\?oc=[0-9]+)?", link) or len(link) > 2048:
            continue
        publisher = _clean(item.findtext("source"), 125)
        title = _clean(item.findtext("title"), 500)
        if publisher:
            title = title.removesuffix(" - " + publisher)
        if not title:
            continue
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            _require(stamp.tzinfo is not None)
        except (ValueError, TypeError, OverflowError):
            continue
        valid += 1
        if (not _matches(words, title) or (category == "cyber" and not _INCIDENTS.search(title))
                or (category == "local" and re.search(r"\bobituar(?:y|ies)\b", title + " " + publisher, re.I))):
            continue
        rows.append({
            "id": "news_" + hashlib.sha256(link.partition("?")[0].encode()).hexdigest(),
            "title": title[:300], "url": link,
            "date": stamp.astimezone(timezone.utc).isoformat(),
            "summary": "Headline only. Verify the report with the original publisher.",
            "source": publisher + " via Google News" if publisher else "Google News",
            "grade": "reported" if publisher else "unverified",
        })
    _require(not items or valid > 0)
    return rows


def _kev(query, get):
    feed = json.loads(get(_KEV))
    _require(isinstance(feed, dict) and isinstance(feed.get("vulnerabilities"), list)
             and feed["vulnerabilities"] and feed.get("count") == len(feed["vulnerabilities"]))
    words = _terms(query)
    rows = []
    for item in feed["vulnerabilities"]:
        _require(isinstance(item, dict))
        key = _clean(item.get("cveID"))
        title = _clean(item.get("vulnerabilityName"))
        _require(re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,}", key) and title and isinstance(item.get("dateAdded"), str))
        if words and not _matches(words, " ".join([key, title, _clean(item.get("vendorProject")), _clean(item.get("product"))])):
            continue
        rows.append({
            "id": key, "title": f"{key} | {title}"[:300],
            "date": date.fromisoformat(item["dateAdded"]).isoformat(),
            "url": "https://nvd.nist.gov/vuln/detail/" + key,
            "summary": "CISA added this issue to its known exploited list. It does not establish a breach of your device or organization. Check vendor updates.",
            "source": "CISA Known Exploited Vulnerabilities", "grade": "official",
        })
    return rows


def _weather(code, get):
    key = "area" if len(code) == 2 else "zone"
    feed = json.loads(get(_WEATHER + "active?" + urlencode({key:code}), {"Accept":"application/geo+json"}))
    _require(isinstance(feed, dict) and feed.get("type") == "FeatureCollection"
             and isinstance(feed.get("features"), list))
    rows = []
    for item in feed["features"]:
        _require(isinstance(item, dict) and isinstance(item.get("properties"), dict))
        info = item["properties"]
        _require(isinstance(info.get("status"), str))
        if info["status"] != "Actual" or info.get("messageType") == "Cancel":
            continue
        identifier = info.get("id")
        title = _clean(info.get("headline")) or _clean(info.get("event"))
        _require(title and isinstance(identifier, str) and
                 re.fullmatch(r"urn:oid:[0-9A-Za-z.-]{1,250}", identifier))
        fields = [_clean(info.get(k), 380) for k in ("severity", "areaDesc")]
        if info.get("expires"):
            fields.append("Expires " + _instant(info["expires"]))
        fields.append("Read the full official notice for areas and instructions.")
        rows.append({
            "id": identifier, "title": title, "url": _WEATHER + identifier,
            "date": _instant(info.get("sent")), "source": "US National Weather Service",
            "summary": " | ".join(filter(None, fields))[:1800], "grade": "official",
        })
    return rows


def fetch(category, query, get):
    """Return the latest 100 unique source records. A failed feed raises rather than reporting success."""
    validate(category, query)
    query = " ".join(query.split())
    if category == "cyber" and query.split()[0].casefold() == "kev":
        rows = _kev(query.partition(" ")[2], get)
    elif category == "local" and re.fullmatch(r"[A-Z]{2}(?:[CZ][0-9]{3})?", query.upper()):
        rows = _weather(query.upper(), get)
    else:
        rows = _news(category, query, get)
    latest = {}
    for row in sorted(rows, key=lambda r: r["date"], reverse=True):
        latest.setdefault(row["id"], row)
    return list(latest.values())[:100]
