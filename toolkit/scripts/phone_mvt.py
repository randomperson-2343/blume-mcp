"""Count existing local MVT alerts. Never acquire, inspect or contact a device.

Format reference: mvt-project/mvt v2026.12.28, src/mvt/common/{alerts,
command,module}.py. The aggregate and the per-module files repeat alerts.
MVT omits the aggregate when it has no alerts. Absence cannot establish a
successful scan. Neither format proves provenance or identifies the platform.
"""
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import stat

import device_review


_MAX_ENTRIES = 1024
_MAX_FILES = 128
_MAX_BYTES = 8 * 1024 * 1024
_MAX_ALERTS = 20_000
_LEVELS = ("INFORMATIONAL", "LOW", "MEDIUM", "HIGH", "CRITICAL")
_FIELDS = {"level", "module", "event_time", "event", "message", "matched_indicator"}
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
_DETECTED = re.compile(r"([a-z0-9][a-z0-9_-]{0,99})_detected\.json")

# Exclusive built-in module names are hints, never inferred from user data.
# SMS is shared. Unknown plug-ins cannot be attributed to either platform.
_MODULES = {
    "ios": frozenset("""
        backup_info configuration_profiles manifest profile_events analytics
        analytics_ios_versions cache_files filesystem netusage safari_favicon
        shutdown_log ios_version_history webkit_indexeddb webkit_local_storage
        webkit_safari_view_service applications calendar calls chrome_favicon
        chrome_history contacts firefox_favicon firefox_history global_preferences
        id_status_cache interaction_c locationd_clients datausage os_analytics_ad_daily
        safari_browser_state safari_history shortcuts sms_attachments tcc
        webkit_resource_load_statistics webkit_session_resource_log whatsapp
        whatsapp_contacts sysdiagnose_info
    """.split()),
    "android": frozenset("""
        aqf_files aqf_get_prop aqf_log_timestamps aqf_packages aqf_processes
        aqf_settings browser_history magisk_modules mounts root_binaries
        dumpsys_accessibility dumpsys_activities dumpsys_adb_state dumpsys_appops
        dumpsys_battery_daily dumpsys_battery_history dbinfo dumpsys_get_prop
        dumpsys_packages dumpsys_platform_compat dumpsys_receivers
        bugreport_timestamps processes settings tombstones connect_event
        dns_event security_event
    """.split()),
}


@contextmanager
def _folder(path):
    # Windows uses device_review's reparse point and local drive checks.
    # On POSIX, keep the selected directory pinned even if a parent changes.
    if os.name == "nt":
        yield None
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _read(path, fd, limit):
    if fd is None:
        return device_review._small_file(path, limit)
    info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= limit):
        raise ValueError
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(path.name, flags, dir_fd=fd), "rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError
        data = stream.read(info.st_size + 1)
        end = os.fstat(stream.fileno())
        if (len(data) != info.st_size or end.st_size != info.st_size
                or end.st_mtime_ns != info.st_mtime_ns or end.st_nlink != 1):
            raise ValueError
        return data


def _names(directory, fd):
    candidates = []
    with os.scandir(directory if fd is None else fd) as entries:
        for index, entry in enumerate(entries):
            if index >= _MAX_ENTRIES:
                raise ValueError
            info = entry.stat(follow_symlinks=False)
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & 0x400):
                raise ValueError
            if entry.name == "alerts.json" or entry.name.endswith("_detected.json"):
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or len(candidates) >= _MAX_FILES):
                    raise ValueError
                candidates.append(entry.name)
    # Do not open any extracted evidence, logs, timelines, or duplicate files.
    return ["alerts.json"] if "alerts.json" in candidates else sorted(candidates)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def _count(data, name, platform, out):
    shard = _DETECTED.fullmatch(name)
    if not shard and name != "alerts.json":
        raise ValueError
    rows = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique,
                      parse_constant=_finite, parse_float=_finite)
    if type(rows) is not list or not rows or len(rows) + out["alerts"] > _MAX_ALERTS:
        raise ValueError
    other = "ios" if platform == "android" else "android"
    for row in rows:
        if type(row) is not dict or row.keys() != _FIELDS:
            raise ValueError
        level, module = row["level"], row["module"]
        if (level not in _LEVELS or type(module) is not str or not _SLUG.fullmatch(module)
                or type(row["message"]) is not str or not row["message"].strip()
                or type(row["event"]) is not dict
                or (row["event_time"] is not None and type(row["event_time"]) is not str)
                or module in _MODULES[other]
                or (shard and shard[1] in _MODULES[other])):
            raise ValueError
        if module in _MODULES[platform]:
            out["platform_unknown"] = 0
        # Older exports may retain a match inside the event. Count once per
        # alert, even if both the alert and the event include the indicator.
        indicator = row["matched_indicator"]
        if indicator is None:
            indicator = row["event"].get("matched_indicator")
        if indicator is not None:
            if (type(indicator) is not dict
                    or not all(type(indicator.get(k)) is str and indicator[k].strip()
                               for k in ("type", "value"))):
                raise ValueError
            out["indicator_matches"] += 1
        out[level.lower()] += 1
        out["alerts"] += 1
    out["reports"] += 1


def scan(path: Path, platform: str) -> dict[str, int]:
    """Read one absolute local MVT report path or its immediate output folder.

    incomplete means module files only. platform_unknown means no exclusive
    module identifies the selected OS. Neither flag measures device coverage.
    """
    try:
        if (not isinstance(path, Path) or platform not in ("ios", "android")
                or not str(path).isprintable() or len(path.parts) > 128
                or (os.name == "nt" and ":" in str(path)[2:])):
            raise ValueError
        info = device_review._checked(path)
        single = stat.S_ISREG(info.st_mode)
        if not (single or stat.S_ISDIR(info.st_mode)):
            raise ValueError
        if single and path.name != "alerts.json" and not _DETECTED.fullmatch(path.name):
            raise ValueError
        directory = path.parent if single else path
        out = {level.lower(): 0 for level in _LEVELS}
        out.update(alerts=0, indicator_matches=0, reports=0, platform_unknown=1)
        with _folder(directory) as fd:
            names = [path.name] if single else _names(directory, fd)
            if not names:
                raise ValueError
            out["incomplete"] = int("alerts.json" not in names)
            remaining = _MAX_BYTES
            for name in names:
                data = _read(directory / name, fd, remaining)
                remaining -= len(data)
                _count(data, name, platform, out)
        return out
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        pass
    # Raise outside the handler so no nested error can retain a path or record.
    raise ValueError("Choose a readable, nonempty local MVT alerts report for this platform.")
