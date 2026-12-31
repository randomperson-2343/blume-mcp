"""Public Transport for London JamCam status. Only metadata enters Watch."""
from datetime import datetime, timedelta, timezone
import json
import re

HOSTS = {"api.tfl.gov.uk", "s3-eu-west-1.amazonaws.com"}
HINTS = {"local": "London traffic camera status by road or junction, such as jamcam Westminster Bridge or jamcam A406"}
_CATALOG = "https://api.tfl.gov.uk/Place/Type/JamCam"
_BASE = "https://s3-eu-west-1.amazonaws.com/jamcams.tfl.gov.uk/"
_PREFIX = "JamCams_"


def validate(category, query):
    if (category != "local" or not isinstance(query, str) or len(query) > 120
            or not query.isprintable() or not query.strip().casefold().startswith("jamcam ")):
        raise ValueError(HINTS["local"])
    name = query.strip().split(None, 1)[1]
    if (sum(c.isalnum() for c in name) < 2
            or not all(c.isalnum() or c in " -/.,'&()’" for c in name)
            or re.search(r"//|\.\.|\bwww\.", name, re.I)):
        raise ValueError(HINTS["local"])


def _station(item):
    if not isinstance(item, dict) or item.get("placeType") != "JamCam":
        return None
    key, name, details = item.get("id"), item.get("commonName"), item.get("additionalProperties")
    if (not isinstance(key, str) or not re.fullmatch(r"JamCams_[0-9]{5}\.[0-9]{5}", key)
            or not isinstance(name, str) or not 1 <= len(name.strip()) <= 150 or not name.isprintable()
            or not isinstance(details, list)):
        return None
    fields = {}
    for prop in details:
        if isinstance(prop, dict) and prop.get("key") in ("available", "videoUrl"):
            if prop["key"] in fields:
                return None
            fields[prop["key"]] = prop.get("value")
    expected = _BASE + key[len(_PREFIX):] + ".mp4"
    if fields.get("videoUrl") != expected or fields.get("available") not in ("true", "false"):
        return None
    return key, name.strip(), fields["available"] == "true", expected


def _status(available, url, get):
    if not available:
        return "TfL lists this camera as unavailable.", ""
    stamp = get.clip(url)
    if isinstance(stamp, datetime) and stamp.utcoffset() is not None:
        stamp = stamp.astimezone(timezone.utc)
        age = datetime.now(timezone.utc) - stamp
        if age > timedelta(minutes=15):
            return "TfL lists this camera as available. Stale clip, updated over 15 minutes before the check.", stamp.isoformat()
        if age >= timedelta():
            return "TfL lists this camera as available. Recent clip, updated within 15 minutes of the check.", stamp.isoformat()
    return "TfL lists this camera as available. Clip availability and freshness are unverified.", ""


def fetch(category, query, get):
    """Filter the public catalog locally and check up to two matching clip headers."""
    validate(category, query)
    term = query.strip().split(None, 1)[1].casefold()
    payload = json.loads(get(_CATALOG))
    if not isinstance(payload, list):
        raise ValueError("Unexpected TfL catalog format.")
    stations = {}
    for entry in payload:
        station = _station(entry)
        if station is None:
            continue
        key = station[0]
        if key in stations and stations[key] != station:
            raise ValueError("Conflicting TfL records.")
        stations[key] = station
    if not stations:
        raise ValueError("No valid TfL camera records.")
    matches = [s for s in stations.values() if term in s[1].casefold()]
    matches.sort(key=lambda s: (not s[2], s[0]))
    rows = []
    for key, name, available, url in matches[:2]:
        status, stamp = _status(available, url, get)
        rows.append({
            "id": "tfl:" + key, "title": "London JamCam | " + name, "url": url, "date": stamp,
            "summary": status + " Metadata only. No footage analyzed or stored.",
            "source": "Powered by TfL Open Data", "grade": "official",
        })
    return rows
