"""DriveBC and Caltrans public traffic catalogs. Filter locally without requesting images."""
from datetime import datetime, timedelta, timezone
from html import unescape
import json
import re

HOSTS = {"www.drivebc.ca", "cwwp2.dot.ca.gov"}
_BC = "https://www.drivebc.ca"
_CA = "https://cwwp2.dot.ca.gov/data"
_CREDIT = "DriveBC. Contains information licensed under the Open Government Licence – British Columbia."


def _text(s):
    if not isinstance(s, str):
        return ""
    return " ".join(unescape(re.sub(r"<[^>]{1,500}>", "", s[:1200])).split())[:350]


def _qualified(term, *fields):
    search = " ".join(fields).casefold()
    return all(word in search for word in term.casefold().split())


def _bc(info, term):
    num = info.get("id")
    links = info.get("links")
    if (type(num) is not int or not 1 <= num <= 99999999 or info.get("should_appear") is not True
            or not isinstance(links, dict) or not isinstance(links.get("imageDisplay"), str)
            or not re.fullmatch(rf"/images/{num}\.jpg(?:\?t=[0-9]{{1,14}})?", links["imageDisplay"])):
        return None
    name = _text(info.get("name_override")) or _text(info.get("name"))
    if not name:
        return None
    caption = _text(info.get("caption_override")) or _text(info.get("caption"))
    area = _text(info.get("region_name"))
    if term.casefold() != area.casefold() and not _qualified(term, name, caption):
        return False
    stamp = ""
    freshness = "Image age unknown."
    try:
        modified = datetime.fromisoformat(info.get("last_update_modified", "").replace("Z", "+00:00"))
        if modified.utcoffset() is not None:
            modified = modified.astimezone(timezone.utc)
            age = datetime.now(timezone.utc) - modified
            if age >= timedelta():
                stamp = modified.isoformat()
                freshness = ("Stale image at check, over 15 minutes old." if age > timedelta(minutes=15)
                             else "Image updated within 15 minutes of the check.")
    except (ValueError, TypeError, AttributeError, OverflowError):
        pass
    if info.get("is_on") is False:
        state = "DriveBC reports offline."
    elif info.get("marked_stale") is True or info.get("marked_delayed") is True:
        state = "DriveBC flags a stale or delayed image."
    elif info.get("is_on") is True:
        state = "DriveBC lists this camera as on."
    else:
        state = "Service status unknown."
    credit = _text(info.get("credit"))
    return dict(id=f"cam:bc:{num}", title=f"DriveBC | {name}"[:300], date=stamp, grade="official",
                source=_CREDIT, url=f"{_BC}/images/{num}.jpg",
                summary=" ".join(filter(None, [state, freshness, credit, area, caption])))


def _ca(info, term, district):
    camera = info.get("cctv")
    if not isinstance(camera, dict):
        return None
    location, images = camera.get("location"), camera.get("imageData")
    if (not isinstance(location, dict) or str(location.get("district")) != str(district)
            or not isinstance(images, dict) or not isinstance(images.get("static"), dict)):
        return None
    url = images["static"].get("currentImageURL")
    prefix = f"{_CA}/d{district}/cctv/image/"
    if not isinstance(url, str) or not url.startswith(prefix):
        return None
    match = re.fullmatch(r"([a-zA-Z0-9_-]{1,140})/\1\.jpg", url[len(prefix):])
    name = _text(location.get("locationName"))
    if not name or not match:
        return None
    town = _text(location.get("nearbyPlace"))
    if not _qualified(term, name, town, _text(location.get("route"))):
        return False
    status = str(camera.get("inService")).lower()
    state = {"true":"Listed in service.", "false":"Listed out of service."}.get(status, "Service status unknown.")
    # recordEpoch is the catalog entry creation date, not the image capture time.
    return dict(id=f"cam:ca:d{district}:{match[1]}", title=" | ".join(filter(None, ["Caltrans", town, name]))[:300],
                url=url, source=f"California Department of Transportation (Caltrans), District {district}",
                grade="official", date="", summary=state+" Image age unknown. Check the public image for its timestamp.")


def fetch(region, term, get):
    """One catalog request. The optional California d1 to d12 prefix selects a district."""
    if (region not in ("bc", "ca") or not isinstance(term, str) or len(term)>120 or not term.isprintable()
            or "://" in term or "@" in term or "\\" in term or ".." in term):
        raise ValueError("Use a public road or place name.")
    term = term.strip()
    if region == "ca":
        prefix, _, rest = term.partition(" ")
        district = 4
        if re.fullmatch(r"[dD][0-9]+", prefix):
            district = int(prefix[1:])
            if not 1 <= district <= 12:
                raise ValueError("Choose d1 through d12.")
            term = rest
        data = json.loads(get(f"{_CA}/d{district}/cctv/cctvStatusD{district:02}.json"))
        rows = data.get("data") if isinstance(data, dict) else None
    else:
        rows = json.loads(get(_BC + "/api/webcams/"))
    matches = {}
    valid = False
    if isinstance(rows, list):
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            item = _bc(entry, term) if region=="bc" else _ca(entry, term, district)
            if item is None:
                continue
            valid = True
            if item:
                matches.setdefault(item["id"], item)
    if not valid:
        raise ValueError("No valid public camera records in this catalog.")
    return [matches[k] for k in sorted(matches)[:8]]
