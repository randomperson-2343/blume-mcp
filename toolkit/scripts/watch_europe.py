"""Official road weather metadata from Fintraffic. No media downloads."""
from datetime import datetime, timedelta, timezone
import gzip
import io
import json
import re
import unicodedata

HOSTS = {"tie.digitraffic.fi"}
_STATIONS = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
_LIMIT = 4 * 1024 * 1024
_CREDIT = ("Filtered road weather data and calculated freshness from "
           "https://www.digitraffic.fi/en/road-traffic/ under CC BY 4.0 "
           "https://creativecommons.org/licenses/by/4.0/")


def _load(get, suffix, key):
    raw = get(_STATIONS + suffix, {"Accept-Encoding": "gzip", "Digitraffic-User": "BlumeWatch/0.7.1"})
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Fintraffic feed too large.")
    payload = json.loads(raw)
    rows = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Fintraffic feed unavailable.")
    return rows


def _fold(text):
    plain = unicodedata.normalize("NFKD", text.casefold().replace("_", " "))
    return "".join(c for c in plain if not unicodedata.combining(c))


def _views(rows):
    selected = {}
    for feature in rows:
        station = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(station, dict):
            continue
        key, name, presets = station.get("id"), station.get("name"), station.get("presets")
        if (not isinstance(key, str) or not re.fullmatch(r"C[0-9]{5}", key)
                or feature.get("id") != key or not isinstance(name, str) or not name.isprintable()
                or not 1 <= len(name.strip()) <= 150 or not isinstance(presets, list)):
            continue
        # Keep one stable view for each road station, independent of refresh order.
        views = [p["id"] for p in presets if isinstance(p, dict) and p.get("inCollection") is True
                 and isinstance(p.get("id"), str) and re.fullmatch(key + r"[0-9]{2}", p["id"])]
        if not views:
            continue
        collecting = station.get("collectionStatus") == "GATHERING"
        condition = station.get("state") in (None, "OK", "REPAIR_MAINTENANCE_DONE", "OK_FAULT_DOUBT_CANCELLED")
        selected[key] = (min(views), name.replace("_", " ").strip(), collecting, condition)
    if not selected:
        raise ValueError("No active Fintraffic presets.")
    return selected


def _freshness(value, now):
    if isinstance(value, str) and len(value) <= 40:
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo and stamp <= now:
                status = ("Recent weather image at last check (within 15 minutes)."
                          if now - stamp <= timedelta(minutes=15)
                          else "Stale weather image at last check (over 15 minutes old).")
                return status, stamp.astimezone(timezone.utc).isoformat()
        except (OverflowError, ValueError):
            pass
    return "Image freshness unknown.", ""


def fetch(region, term, get):
    """Search the official Finnish catalog locally. Only preset measurements date a view."""
    if region != "fi" or not isinstance(term, str) or len(term) > 120 or not term.isprintable():
        raise ValueError("Use a Finnish town or road name.")
    stations = _views(_load(get, "", "features"))
    words = _fold(term).split()
    matches = [key for key, (_, name, _, _) in sorted(stations.items())
               if all(word in _fold(name) for word in words)][:8]
    if not matches:
        return []
    times = {}
    for row in _load(get, "/data", "stations"):
        if not isinstance(row, dict) or row.get("id") not in matches or not isinstance(row.get("presets"), list):
            continue
        preset = stations[row["id"]][0]
        for p in row["presets"]:
            if isinstance(p, dict) and p.get("id") == preset:
                times[preset] = p.get("measuredTime")
    now = datetime.now(timezone.utc)
    result = []
    for key in matches:
        preset, name, collecting, condition = stations[key]
        if not collecting:
            status, stamp = "Fintraffic is not collecting this view.", ""
        elif not condition:
            status, stamp = "Station condition uncertain. Image freshness unknown.", ""
        else:
            status, stamp = _freshness(times.get(preset), now)
        result.append({"id": "cam:fi:" + preset, "title": "Finland | " + name,
                       "url": "https://weathercam.digitraffic.fi/" + preset + ".jpg",
                       "date": stamp, "grade": "official", "source": "Fintraffic / digitraffic.fi",
                       "summary": status + " " + _CREDIT})
    return result
