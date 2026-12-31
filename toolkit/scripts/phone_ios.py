"""Offline counts from one user-selected Apple export. No device discovery or IO on import.

See https://developer.apple.com/documentation/network/inspecting-app-activity-data
for Apple's interval and network activity formats. A match or domainType of 1
is a reason to review the original report locally, not evidence of compromise.
"""
import io
import json
import os
from pathlib import Path
import plistlib
import re
import stat

import device_review


_MAX_BYTES = 32 * 1024**2
_MAX_LINE = 128 * 1024
_MAX_ROWS = 250_000
_MAX_COUNT = 2_147_483_647
_CATEGORIES = {
    "camera": "camera_accesses", "microphone": "microphone_accesses",
    "location": "location_accesses", "screenRecording": "screen_recording_accesses",
    "contacts": "contacts_accesses", "photos": "photos_accesses",
    "mediaLibrary": "media_library_accesses",
}
_KINDS = {"intervalBegin": 1, "intervalEnd": 2}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _check_path(path):
    if (not isinstance(path, Path) or not str(path).isprintable()
            or (os.name == "nt" and ":" in str(path)[2:])):
        raise ValueError


def _text(value):
    if (type(value) is not str or not 1 <= len(value) <= 512
            or not value.isprintable() or value.strip() != value):
        raise ValueError
    return value


def _host(value):
    # Some reports include local or IP destinations. Count them, but only
    # compare exact ASCII DNS indicators. Never resolve, decode or follow URLs.
    name = _text(value).removesuffix(".")
    if not name or name.endswith(".") or any(c.isspace() or c in "/\\@?#" for c in name):
        raise ValueError
    return name.lower() if name.isascii() else name


def _fqdn(value):
    host = _host(value)
    labels = host.split(".")
    if (len(host) > 253 or len(labels) < 2 or labels[-1].isdigit()
            or not all(_LABEL.fullmatch(part) for part in labels)):
        raise ValueError
    return host


def _indicators(values, normalize):
    if type(values) not in (set, frozenset, list, tuple) or len(values) > _MAX_ROWS:
        raise ValueError
    return {normalize(v) for v in values}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid(_):
    raise ValueError


def _records(data):
    stream = io.BytesIO(data)
    if data.startswith(b"\xef\xbb\xbf"):
        stream.seek(3)
    count = 0
    lines = iter(lambda: stream.readline(_MAX_LINE + 1), b"")
    for number, line in enumerate(lines, 1):
        if number > 2 * _MAX_ROWS or len(line) > _MAX_LINE:
            raise ValueError
        if not line.strip(b"\r\n\t "):
            continue
        count += 1
        if count > _MAX_ROWS:
            raise ValueError
        row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid)
        if type(row) is not dict:
            raise ValueError
        yield row
    if not count:
        raise ValueError


def _activity(data, indicators):
    counts = dict.fromkeys(_CATEGORIES.values(), 0)
    counts.update(other_accesses=0, network_records=0, network_hits=0)
    intervals, apps, hosts, tracking = {}, set(), set(), set()
    for row in _records(data):
        if row["type"] == "access":
            key = _text(row["identifier"])
            app = _text(row["accessor"]["identifier"])
            category = _text(row["category"])
            bit = _KINDS[row["kind"]]
            if key in intervals:
                original_app, original_category, previous = intervals[key]
                if (original_app, original_category) != (app, category):
                    raise ValueError
                bit |= previous
            else:
                counts[_CATEGORIES.get(category, "other_accesses")] += 1
            intervals[key] = app, category, bit
        elif row["type"] == "networkActivity":
            app = _text(row["bundleID"])
            host = _host(row["domain"])
            hits, classification = row["hits"], row["domainType"]
            if (type(hits) is not int or not 0 <= hits <= _MAX_COUNT - counts["network_hits"]
                    or type(classification) is not int or classification not in (1, 2)):
                raise ValueError
            counts["network_records"] += 1
            counts["network_hits"] += hits
            hosts.add(host)
            if classification == 1:
                tracking.add(host)
        else:
            raise ValueError
        apps.add(app)
    counts.update(access_intervals=len(intervals),
                  unpaired_intervals=sum(bits != 3 for _, _, bits in intervals.values()),
                  distinct_apps=len(apps), unique_domains=len(hosts),
                  potential_tracking_domains=len(tracking))
    if indicators:
        counts["indicator_matches"] = len(hosts & indicators)
    return counts


def scan(path: Path, domains=frozenset()) -> dict[str, int]:
    """Count distinct access intervals, network records, contacts and exact domain matches."""
    try:
        _check_path(path)
        if path.suffix.lower() not in {".ndjson", ".jsonl", ".json"}:
            raise ValueError
        indicators = _indicators(domains, _fqdn)
        return _activity(device_review._small_file(path, _MAX_BYTES), indicators)
    except Exception:
        pass
    # Keep file names, input fragments and chained parser exceptions out of CLI errors.
    raise ValueError("Select a supported, readable local App Privacy Report of up to 32 MiB.")


def _inventory(data):
    if data.startswith(b"bplist00"):
        # Bound allocation from the binary plist's declared object count.
        objects = int.from_bytes(data[-24:-16], "big")
        if len(data) < 40 or not 1 <= objects <= min(len(data), 500_000):
            raise ValueError
    elif b"<!ENTITY" in data or data.count(b"<") > 1_000_000:
        raise ValueError
    info = plistlib.loads(data)
    if type(info) is not dict:
        raise ValueError
    # Prefer the installed-app inventory. Fall back to the keys of the
    # per-application dictionary. Its values are never inspected or returned.
    if "Installed Applications" in info:
        apps = info["Installed Applications"]
        if type(apps) is not list:
            raise ValueError
    else:
        apps = info["Applications"]
        if type(apps) is not dict:
            raise ValueError
    if len(apps) > _MAX_ROWS:
        raise ValueError
    return {_text(item) for item in apps}


def backup(path: Path, bundle_ids=frozenset()) -> dict[str, int]:
    """Inspect only a local backup's Info.plist, never the backup database or app files."""
    try:
        _check_path(path)
        indicators = _indicators(bundle_ids, _text)
        if stat.S_ISDIR(device_review._checked(path).st_mode):
            path = path / "Info.plist"
        if path.name != "Info.plist":
            raise ValueError
        apps = _inventory(device_review._small_file(path, _MAX_BYTES))
        counts = {"installed_apps": len(apps)}
        if indicators:
            counts["indicator_matches"] = len(apps & indicators)
        return counts
    except Exception:
        # XML and binary parser errors can include untrusted data.
        pass
    raise ValueError("Select a local backup with a readable app inventory of up to 32 MiB.")
