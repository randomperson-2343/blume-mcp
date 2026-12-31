"""Offline subset of simple STIX indicators and AndroidQF package metadata.
Treat input as untrusted data. Never interpret expressions or contact a domain.
"""
import json
import re
from datetime import datetime, timezone
from device_review import _small_file

_PATTERN = re.compile(
    r"""\[\s*(domain-name:value|app:id|file:hashes\.(?:sha256|'sha-256'|sha-256|'sha256'))\s*"""
    r"""=\s*'([a-zA-Z0-9._-]{1,255})'\s*\]""", re.ASCII | re.I)
_APP = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")
_HEX = re.compile(r"[a-fA-F0-9]{64}")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _invalid(_):
    raise ValueError


def _read(path, size):
    return json.loads(_small_file(path, size).decode("utf-8-sig"),
                      object_pairs_hook=_unique, parse_constant=_invalid)


def _active(record, now):
    for field in ("valid_from", "valid_until"):
        if field not in record:
            continue
        value = record[field]
        if not isinstance(value, str) or len(value) > 45:
            return False
        try:
            when = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
        except ValueError:
            return False
        if when.tzinfo is None or (now < when if field == "valid_from" else now >= when):
            return False
    return True


def load(path, source):
    """Return recognized exact values for this source and counts of skipped patterns."""
    allowed = {"ios_report": {"domains"}, "ios_backup": {"apps"},
               "android_packages": {"apps", "hashes"}}[source]
    if path.suffix.lower() not in (".stix2", ".stix", ".json"):
        raise ValueError
    data = _read(path, 16 * 1024**2)
    if not isinstance(data, dict) or data.get("type") != "bundle":
        raise ValueError
    objects = data.get("objects")
    if not isinstance(objects, list) or not 1 <= len(objects) <= 100000:
        raise ValueError
    now = datetime.now(timezone.utc)
    values = {"domains": set(), "apps": set(), "hashes": set()}
    ignored = 0
    for row in objects:
        if type(row) is not dict:
            raise ValueError
        if row.get("type") != "indicator":
            continue
        pattern = row.get("pattern")
        m = _PATTERN.fullmatch(pattern.strip()) if type(pattern) is str and len(pattern) < 512 else None
        if (not m or row.get("pattern_type", "stix") != "stix" or row.get("revoked", False) is not False
                or not _active(row, now)):
            ignored += 1
            continue
        kind, value = m[1].lower(), m[2]
        if kind == "domain-name:value":
            key, value = "domains", value.lower().removesuffix(".")
            valid = (len(value) <= 253 and "." in value and not value.rsplit(".", 1)[-1].isdigit() and
                     all(_LABEL.fullmatch(p) for p in value.split(".")))
        elif kind == "app:id":
            key, valid = "apps", _APP.fullmatch(value)
        else:
            key, value, valid = "hashes", value.lower(), _HEX.fullmatch(value)
        if not valid or key not in allowed:
            ignored += 1
        else:
            values[key].add(value)
    total = sum(map(len, values.values()))
    if not total:
        raise ValueError("No supported active indicators for this source.")
    return values, {"indicators_loaded": total, "indicators_skipped": ignored}


def packages(path, apps=frozenset(), hashes=frozenset()):
    """Match AndroidQF IDs and reported APK file digests. Never open referenced files."""
    if path.name != "packages.json":
        raise ValueError
    data = _read(path, 32 * 1024**2)
    if type(data) is not list or not 1 <= len(data) <= 25000:
        raise ValueError
    out = dict(package_records=len(data), installed_apps=0, unknown_install_state=0,
               apk_hashes=0, missing_hashes=0, no_installer_recorded=0)
    matched = historical = 0
    for package in data:
        if type(package) is not dict:
            raise ValueError
        name, files = package.get("name"), package.get("files")
        if (type(name) is not str or not 1 <= len(name) <= 255 or not _APP.fullmatch(name)
                or not any(k in package for k in ("system", "installed", "files", "installer"))):
            raise ValueError
        installed = package.get("installed")
        if any(package.get(k) is not None and type(package[k]) is not bool for k in ("installed","system")):
            raise ValueError
        out["installed_apps"] += int(installed is True)
        out["unknown_install_state"] += int(installed is None)
        if (installed is True and package.get("system") is False and
                package.get("installer") in ("null", "", None)):
            out["no_installer_recorded"] += 1
        if files is None:
            files = []
        if not isinstance(files, list) or len(files) > 2048:
            raise ValueError
        hit = name in apps
        if not files:
            out["missing_hashes"] += 1
        for f in files:
            if type(f) is not dict:
                raise ValueError
            value = f.get("sha256")
            if value is None or value == "":
                out["missing_hashes"] += 1
            elif type(value) is str and _HEX.fullmatch(value):
                out["apk_hashes"] += 1
                hit |= value.lower() in hashes
            else:
                raise ValueError
        if hit:
            matched += 1
            historical += int(installed is False)
    if apps or hashes:
        out.update(indicator_matches=matched, uninstalled_matches=historical)
    return out
