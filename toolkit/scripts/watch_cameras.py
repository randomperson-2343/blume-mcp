"""Build a local, script-free map of public area totals. No device or network access."""
import csv
from dataclasses import dataclass
from datetime import date
from html import escape
from io import StringIO
import math
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Optional
from urllib.parse import urlsplit

from device_review import _checked, _small_file
from privacy_cli import choose, secret

EXAMPLE = Path(__file__).resolve().parents[2] / "docs" / "camera-example.csv"
HEADER = "area,latitude,longitude,vendor,count,source,date"
LIMIT = 1024 * 1024


@dataclass(frozen=True)
class Record:
    area: str
    center: tuple
    vendor: str
    count: Optional[int]
    source: str
    stamp: str


def _source_host(url):
    if len(url) > 2048 or not url.isascii() or re.search(r"""[\s<>"'\\]""", url):
        raise ValueError
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc.lower() not in (host, host + ":443")
            or len(host) > 253 or not re.fullmatch(r"[a-z]{2,63}", host.split(".")[-1])
            or "." not in host or host.endswith((".localhost", ".local", ".internal", ".onion"))
            or any(not re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
                   for s in host.split("."))):
        raise ValueError
    return host


def _coordinate(value, bound):
    if not re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{1,8})?", value) or abs(float(value)) > bound:
        raise ValueError
    return round(float(value), 2)


def read_csv(path):
    if path.suffix.lower() != ".csv" or (os.name == "nt" and ":" in str(path)[2:]):
        raise ValueError
    raw = _small_file(path, LIMIT).decode("utf-8-sig")
    rows = csv.reader(StringIO(raw, newline=""), strict=True)
    if next(rows, None) != HEADER.split(","):
        raise ValueError
    records, centers = {}, {}
    snapshot = None
    for row in rows:
        if not row:
            continue
        if len(row) != 7 or len(records) >= 512 or any(s and not s.isprintable() for s in row):
            raise ValueError
        area, lat, lon, vendor, count, source, stamp = [s.strip() for s in row]
        if not (1 <= len(area) <= 64 and 1 <= len(vendor) <= 64):
            raise ValueError
        center = _coordinate(lat, 90), _coordinate(lon, 180)
        key = area.casefold(), vendor.casefold()
        if (key in records or centers.setdefault(key[0], center) != center or len(centers) > 60
                or (count and not re.fullmatch("[0-9]{1,7}", count))
                or date.fromisoformat(stamp).isoformat() != stamp or snapshot not in (None, stamp)):
            raise ValueError
        snapshot = stamp
        _source_host(source)
        records[key] = Record(area, center, vendor, int(count) if count else None, source, stamp)
    if not records:
        raise ValueError
    return records


def _total(records):
    values = [r.count for r in records]
    known = [n for n in values if n is not None]
    if not known:
        return "?", "unknown"
    if len(known) != len(values):
        return f"{sum(known):,}+", "partial"
    return f"{sum(known):,}", "positive" if sum(known) else "zero"


def _map(areas):
    # Project relative area centers onto the nearest free slot so labels never overlap.
    cols = max(3, math.ceil(math.sqrt(len(areas) * 1.5)))
    rows = max(3, math.ceil(len(areas) / cols) + 1)
    width, height = 184 * cols, 108 * rows
    slots = [(x, y) for y in range(rows) for x in range(cols)]
    ys, xs = zip(*(records[0].center for records in areas.values()))

    def scale(value, values):
        span = max(values) - min(values)
        return (value - min(values)) / span if span else 0.5

    parts = [f'<svg role="img" aria-label="Area totals listed by vendor below" '
             f'viewBox="0 0 {width} {height}" style="min-width:{width}px">']
    for records in areas.values():
        area = records[0].area
        lat, lon = records[0].center
        x = scale(lon, xs) * (cols - 1)
        y = (1 - scale(lat, ys)) * (rows - 1)
        slot = min(slots, key=lambda p: (p[0]-x)**2 + (p[1]-y)**2)
        slots.remove(slot)
        total, kind = _total(records)
        label = area if len(area) <= 20 else area[:19] + "…"
        size = 18 if len(total) <= 3 else 12
        parts.append(f'<g transform="translate({slot[0]*184+92} {slot[1]*108+40})">'
                     f'<title>{escape(area)} · {total}</title><rect class="{kind}" '
                     f'x="-47" y="-20" width="94" height="40" rx="20"/>'
                     f'<text y="6" fill="white" font-size="{size}">{total}</text>'
                     f'<text y="41" font-size="13">{escape(label)}</text></g>')
    return "".join(parts) + "</svg>"


def _cell(row):
    if not row:
        return "<td>Unlisted</td>"
    label = "Unknown" if row.count is None else f"{row.count:,}"
    return (f'<td>{label} <a href="{escape(row.source)}" rel="noopener noreferrer nofollow" '
            f'referrerpolicy="no-referrer">{escape(_source_host(row.source))}</a></td>')


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f5;color:#152f3b;font:16px/1.55 system-ui,sans-serif}
main,header div{margin:auto;max-width:1060px;padding:24px}header{background:#122e38;color:white}
h1,h2,p{margin:6px 0 12px}h1{font-size:clamp(1.7rem,5vw,2.5rem)}h2{font-size:1.2rem}
small{font-weight:700;letter-spacing:.13em;color:#9fe7d8}strong{color:#ffc279}
section{background:white;border:1px solid #d8e2e0;border-radius:16px;margin:14px 0;padding:18px;overflow:auto}
figure{margin:0;background:radial-gradient(#c6dad6 1px,transparent 1px) 0 0/18px 18px #f1f7f6}
svg{display:block;width:100%;text-anchor:middle;font-weight:600;fill:#19343e}
.positive{fill:#086f67}.partial{fill:#9c4900}.unknown{fill:#63717a}.zero{fill:#19343e}
table{border-collapse:collapse;width:100%;text-align:left}th,td{padding:10px 8px;border-top:1px solid #e3ebea}
th,td,h2{overflow-wrap:anywhere}a{color:#00685e;display:block;font-size:.82em}
"""


def render(current, previous=None):
    stamp = next(iter(current.values())).stamp
    old = previous or {}
    prior = next(iter(old.values())).stamp if old else ""
    if prior and prior >= stamp:
        raise ValueError
    areas = {}
    for key, row in sorted(current.items()):
        areas.setdefault(key[0], []).append(row)
    vendors = {v: r.vendor for (_, v), r in {**old, **current}.items()}
    total = _total(current.values())[0]
    demo = any(_source_host(r.source) == "example.org" for rows in (current, old) for r in rows.values())
    badge = "<strong>Fictional example included</strong>" if demo else ""
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer"><meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blume Watch · Camera records</title><style>{_STYLE}</style></head>
<body><header><div><small>BLUME WATCH &nbsp; / &nbsp; {stamp}</small> {badge}
<h1>Public camera records</h1>
<p>{total} reported cameras &nbsp; · &nbsp; {len(areas)} areas in this snapshot</p></div></header>
<main><p>Only the records you supplied are shown. Missing data means unknown.
These counts cannot show whether cameras are active or anyone is being watched.</p>
<section><h2>Areas &nbsp; ↑ North</h2><figure>{_map(areas)}</figure>
<p><b>0</b> reported zero &nbsp; · &nbsp; <b>+</b> partial count &nbsp; · &nbsp; <b>?</b> unknown</p>
Schematic only. Area centers are spread out for readability. No device locations.</section>
<p>Grouped by vendor. Sources are unverified. Clicking a source opens an external site.</p>"""]
    if prior:
        parts.append("<p>Change compares matching area and vendor names. Coverage and definitions may differ.</p>")
    for vendor in sorted(vendors):
        parts.append(f"<section><h2>{escape(vendors[vendor])}</h2><table><thead><tr><th>Area</th>")
        if prior:
            parts.append(f"<th>{prior}</th>")
        parts.append(f"<th>{stamp}</th>" + ("<th>Change</th>" if prior else "") + "</tr></thead><tbody>")
        for key in sorted(set(current) | set(old)):
            if key[1] != vendor:
                continue
            before, now = old.get(key), current.get(key)
            parts.append(f'<tr><th scope="row">{escape((now or before).area)}</th>')
            if prior:
                parts.append(_cell(before))
            parts.append(_cell(now))
            if prior:
                known = before and now and None not in (before.count, now.count)
                delta = f"{now.count-before.count:+,}" if known else "Unknown"
                parts.append(f"<td>{delta}</td>")
            parts.append("</tr>")
        parts.append("</tbody></table></section>")
    return "".join(parts) + "</main></body></html>"


def save(report):
    root = Path.home() / ".blume-watch"
    _checked(root.parent)
    for folder in (root, root / "maps"):
        folder.mkdir(mode=0o700, exist_ok=True)
        info = _checked(folder)
        if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and
                (info.st_uid != os.getuid() or info.st_mode & 0o077)):
            raise PermissionError
    path = root / "maps" / ("cameras-" + secrets.token_hex(12) + ".html")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(report)
    return path


def main():
    options = ["Fictional demo", "Map one public CSV", "Compare two public CSVs"]
    try:
        mode = choose("Public camera totals by area", options)
        current, prior = EXAMPLE, None
        if mode != options[0]:
            print("Use public totals and area centers only. No people, addresses or device locations.")
            print("One date per file. Leave unknown counts blank. Use these column names in order.")
            print(HEADER)
            current = Path(secret("Full path to current CSV (hidden) > "))
            if mode == options[2]:
                prior = Path(secret("Full path to earlier CSV (hidden) > "))
            if input("Type CHECK to read locally and save an offline report > ").strip() != "CHECK":
                return
        path = save(render(read_csv(current), read_csv(prior) if prior else None))
        print("Open this file in your browser. Source links leave the offline report.")
        print(path)
    except (InterruptedError, EOFError, KeyboardInterrupt):
        return
    except (OSError, ValueError, csv.Error, Warning):
        print("No map created. Check your selection, full CSV paths, dates, column names and private folder permissions.")
        print("See docs/cameras.md for limits and examples.")
