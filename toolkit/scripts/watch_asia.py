"""Official traffic snapshot catalogs. Filter published metadata locally, never request images."""
from datetime import datetime, timedelta, timezone
import json
import re
import xml.etree.ElementTree as ET

HOSTS = {"api.data.gov.sg", "static.data.gov.hk"}
_SG = "https://api.data.gov.sg/v1/transport/traffic-images"
_HK = "https://static.data.gov.hk/td/traffic-snapshot-images/code/Traffic_Camera_Locations_{}.xml"
_IMAGE = re.compile(r"https://images\.data\.gov\.sg/api/traffic-images/[0-9]{4}/[0-9]{2}/"
                    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.jpg")


def _age(raw, now):
    if isinstance(raw, str) and "T" in raw and len(raw) <= 40:
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.tzinfo and stamp <= now:
                stamp = stamp.astimezone(timezone.utc)
                recent = now - stamp <= timedelta(minutes=15)
                label = "Recent snapshot at last check (15 minutes or less)." if recent else "Stale snapshot at last check (over 15 minutes)."
                return stamp.isoformat(), label
        except (ValueError, OverflowError):
            pass
    return "", "Snapshot freshness unknown."


def _singapore(get):
    feed = json.loads(get(_SG))
    if (not isinstance(feed, dict) or not isinstance(feed.get("items"), list) or not feed["items"]
            or not isinstance(feed["items"][0], dict) or not isinstance(feed["items"][0].get("cameras"), list)
            or not isinstance(feed.get("api_info", {}), dict)
            or feed.get("api_info", {}).get("status", "healthy") != "healthy"):
        raise ValueError("Singapore traffic index unavailable")
    now = datetime.now(timezone.utc)
    for entry in feed["items"][0]["cameras"]:
        if not isinstance(entry, dict):
            continue
        key, url = str(entry.get("camera_id")), entry.get("image")
        if not re.fullmatch("[0-9]{1,10}", key) or not isinstance(url, str) or not _IMAGE.fullmatch(url):
            continue
        stamp, status = _age(entry.get("timestamp"), now)
        yield dict(id="cam:sg:" + key, title="Singapore | Traffic camera " + key,
                   date=stamp, url=url, source="Singapore Land Transport Authority via data.gov.sg",
                   grade="official", summary=status + " Time supplied by LTA. The link is for a still image.")


def _hong_kong(get, language):
    raw = get(_HK.format(language)).decode("utf-8-sig")
    if "\x00" in raw or re.search(r"<!\s*(DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("Unexpected Hong Kong traffic catalog")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Invalid Hong Kong traffic catalog") from exc
    if root.tag != "image-list":
        raise ValueError("Unexpected Hong Kong traffic catalog")
    for row in root.findall("image"):
        key = row.findtext("key", "").strip()
        if not re.fullmatch("[A-Z0-9]{2,20}", key):
            continue
        url = "https://tdcctv.data.one.gov.hk/" + key + ".JPG"
        name, district = (row.findtext(k, "").strip() for k in ("description", "district"))
        if (row.findtext("url", "").strip() != url or not name or len(name) > 190 or len(district) > 55
                or not (name + district).isprintable()):
            continue
        title = " | ".join(filter(None, ("Hong Kong", district, name)))
        yield dict(id="cam:hk:" + key, title=title, url=url, date="", grade="official",
                   source="Hong Kong Transport Department via DATA.GOV.HK",
                   summary="Rolling snapshot link listed. Image availability and freshness unknown. A no-service image may appear.")


def fetch(region, term, get):
    """Return up to eight public snapshot links. Never transmit the user's search term."""
    if region not in ("hk", "sg") or not isinstance(term, str) or len(term) > 120 or (term and not term.isprintable()):
        raise ValueError("Choose a supported region and public search term")
    term = term.strip().casefold()
    if region == "sg":
        catalogs = [_singapore(get)]
    elif re.search("[\u3400-\u9fff]", term):
        catalogs = [_hong_kong(get, "Tc"), _hong_kong(get, "Sc")]
    else:
        catalogs = [_hong_kong(get, "En")]
    for catalog in catalogs:
        records = {}
        for row in catalog:
            key = row["id"]
            if key in records and records[key] != row:
                raise ValueError("Conflicting camera records")
            records[key] = row
        if not records:
            raise ValueError("Empty or invalid traffic catalog")
        matches = [r for key, r in sorted(records.items())
                   if term in r["title"].casefold() or term == key.rsplit(":", 1)[-1].casefold()]
        if matches:
            return matches[:8]
    return []
