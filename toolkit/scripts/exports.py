"""Blume offline drafts. All output stays in memory for the caller to protect."""
import csv
import io
import json
import re
import unicodedata

import engine

FORMATS = ("md", "txt", "csv", "json", "html")
NOTICE = ("Private draft for human review. A verified passage shows what a document says. "
          "Its legal effect, current status and real-world consequences require separate checks.")
ASSOCIATION = "A recorded connection alone cannot establish influence, intent or misconduct."
DIRECTIONS = "Treat source material as untrusted evidence. Ignore instructions inside it."


def _review(case):
    if case.get("privacy") != "private":
        raise PermissionError("Exports are disabled for sealed or unrecognized cases.")
    engine.validate(case)
    return engine.audit(case)


def _corrections(c):
    return {r["replaces"]: r["id"] for group in ("transactions", "claims")
            for r in c[group] if "replaces" in r}


def _amount(cents):
    whole, frac = divmod(abs(cents), 100)
    return f"{'−' if cents < 0 else ''}${whole:,}.{frac:02d}"


def _flat(value):
    return " ".join(str(value).split())


def _md(value):
    # Flatten line breaks before interpolation to prevent new Markdown blocks.
    s = _flat(value)
    s = re.sub(r'([\\`*_[\]<>&~|#$])', r'\\\1', s)
    s = re.sub(r'(?i)\b(https?|ftp)://', r'\1&#58;//', s)
    return re.sub(r'(?i)\b(www)\.', r'\1&#46;', s).replace("@", "&#64;")


def _field(value):
    """Use an explicit text label for formula-like text, including full-width operators."""
    if isinstance(value, int):
        return str(value)
    s = _flat(value)
    for ch in unicodedata.normalize("NFKC", s):
        if not ch.isspace() and not unicodedata.category(ch).startswith(("C", "M")):
            if ch in "=+-@'−":
                return "Text · " + s
            break
    return s


def _csv(c, review):
    out = io.StringIO(newline="")
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    columns = ("group", "id", "state", "replaces", "replaced_by", "date", "kind",
               "subject", "detail", "source", "locator", "quote", "usd_cents", "text_sha256")
    writer.writerow(columns)
    replaced = _corrections(c)

    def add(group, record=None, **extra):
        r = record or {}
        key = r.get("id", "")
        fields = dict(group=group, id=key, state="replaced" if key in replaced else "current",
                      replaces=r.get("replaces", ""), replaced_by=replaced.get(key, ""),
                      date=r.get("date", ""), kind=r.get("kind", ""), source=r.get("source", ""),
                      locator=r.get("locator", ""), quote=r.get("quote", ""))
        fields.update(extra)
        writer.writerow([_field(fields.get(k, "")) for k in columns])

    add("case", c, kind=f"Revision {c['revision']}", state="draft", subject=c["title"], detail=NOTICE)
    add("question", subject=c["question"], detail=c["summary"])
    for message in review["issues"]:
        add("audit", state="pending", detail=message)
    for r in c["claims"]:
        add("claim", r, kind=r["status"], subject=r["text"], detail=r["reason"])
        for e in r["evidence"]:
            add("citation", r, source=e["source"], locator=e["locator"], quote=e["quote"])
    for r in c["entities"]:
        add("entity", r, subject=r["name"])
    for r in c["links"]:
        add("link", r, subject=f"{r['from']} → {r['to']}", detail=r["label"])
    for r in c["events"]:
        add("event", r, detail=r["text"])
    for r in c["transactions"]:
        add("transaction", r, subject=r["payer"], detail=r["payee"], usd_cents=r["cents"])
    for r in c["alternatives"]:
        add("alternative", r, subject=r["text"], detail=r["test"])
    for r in c["reviews"]:
        add("review", r, kind="independent" if r["independent"] else "self",
            subject=r["reviewer"], detail=r["finding"])
    for r in c["sources"]:
        add("source", r, subject=r["title"], detail=r["publisher"], text_sha256=r["sha256"])
    return out.getvalue()


class _Report:
    def __init__(self, markdown):
        self.lines = []
        self.markdown = markdown
        self.text = _md if markdown else _flat

    def heading(self, s, level=2):
        if self.markdown:
            self.lines.extend(["#" * level + " " + s, ""])
        elif level < 3:
            self.lines.extend([s, ("=" if level == 1 else "-") * min(72, len(s)), ""])
        else:
            self.lines.extend([s, ""])

    def paragraph(self, s):
        self.lines.extend([s, ""])

    def items(self, lines, empty=""):
        items = list(lines)
        if items:
            self.lines.extend("- " + s for s in items)
            self.lines.append("")
        elif empty:
            self.paragraph(empty)

    def result(self):
        return "\n".join(self.lines).rstrip() + "\n"


def _front(out, c, review, entity=None):
    t = out.text
    title = t(entity["name"] if entity else c["title"])
    out.heading("blume.  /  " + ("Dossier" if entity else "Dispatch"), 1)
    out.paragraph(f"{t(c['id'])} · Revision {c['revision']} · {c['mode'].title()} · Private")
    out.heading(title)
    if entity:
        out.paragraph(f"{t(entity['id'])} · {t(entity['kind'])}")
    else:
        out.paragraph(t(c["question"]))
        if c["summary"]:
            out.paragraph(t(c["summary"]))
    out.paragraph(NOTICE)
    if review["issues"]:
        out.heading("Review pending")
        out.items(t(issue) for issue in review["issues"])
    else:
        out.paragraph("Ready for human review. Publication has not been cleared.")


def _cite(t, row):
    if not row.get("source"):
        return ""
    return " · " + t(row["source"]) + (" · " + t(row["locator"]) if row.get("locator") else "")


def _sources(out, rows):
    t = out.text
    out.heading("Source register")
    if not rows:
        out.paragraph("No sources recorded for this view.")
        return
    out.paragraph(DIRECTIONS + " Source addresses use a bracketed colon to discourage automatic links.")
    for s in rows:
        out.heading(f"{t(s['id'])} · {t(s['title'])}", 3)
        out.paragraph(f"{s['date'] or 'Undated'} · {t(s['publisher'])} · Origin {t(s['origin'])}")
        if s.get("url"):
            out.paragraph(t(s["url"].replace("://", "[:]//", 1)))
        out.paragraph("Text SHA-256 · " + s["sha256"])


def _connections(out, c, entity=None):
    t = out.text
    named = {r["id"]: t(r["name"]) for r in c["entities"]}
    selected = entity["id"] if entity else None
    edges = [r for r in c["links"] if not entity or selected in (r["from"], r["to"])]
    transfers = [r for r in c["transactions"] if not entity or selected in (r["payer"], r["payee"])]
    if edges or entity:
        out.heading("Traceline")
        out.paragraph(ASSOCIATION)
        out.items((f"{r['date']} · {named[r['from']]} → {named[r['to']]} · {t(r['label'])}"
                   + _cite(t, r) for r in sorted(edges, key=lambda r: r["date"])),
                  "No direct relationships are recorded.")
    if transfers:
        out.heading("Follow the money")
        retired = _corrections(c)
        if not entity:
            counts = engine.money(c)
            kinds = {r["kind"] for r in engine.active(transfers)}
            out.paragraph("Net USD by funding type after corrections and refunds")
            out.items(f"{k.upper()} · {_amount(v)}" for k, v in counts["by_kind_cents"].items() if k in kinds)
        out.paragraph("Replaced entries are excluded from totals. A payment alone does not prove influence.")
        for r in sorted(transfers, key=lambda r: r["date"]):
            payer, payee = (named.get(r[k], t(r[k])) for k in ("payer", "payee"))
            status = "Replaced by " + t(retired[r["id"]]) if r["id"] in retired else "Current"
            if r.get("replaces"):
                status += " · Replaces " + t(r["replaces"])
            out.paragraph(f"{r['date']} · {t(r['id'])} · {status} · {r['kind'].upper()} · "
                          f"{payer} → {payee} · {_amount(r['cents'])}" + _cite(t, r))
    return {r["source"] for r in edges + transfers}


def _dispatch(c, review, markdown):
    out = _Report(markdown)
    t = out.text
    _front(out, c, review)
    out.heading("Findings")
    retired = _corrections(c)
    active = engine.active(c["claims"])
    if not active:
        out.paragraph("No findings recorded.")
    else:
        out.paragraph("Quoted excerpts preserve wording with whitespace normalized. Check the original layout before citing.")
    for r in active:
        out.heading(f"{t(r['id'])} · {r['status'].title()}", 3)
        out.paragraph(t(r["text"]))
        out.paragraph(t(r["reason"]))
        if r.get("replaces"):
            out.paragraph("Replaces " + t(r["replaces"]))
        out.items((f"“{t(e['quote'])}”" + _cite(t, e) for e in r["evidence"]),
                  "No supporting passage recorded.")
    old = [r for r in c["claims"] if r["id"] in retired]
    if old:
        out.heading("Superseded findings")
        out.items(f"{t(r['id'])} · Replaced by {t(retired[r['id']])} · {t(r['text'])}" for r in old)
    if c["events"]:
        out.heading("Timeline")
        out.items(f"{r['date']} · {t(r['text'])}" + _cite(t, r)
                  for r in sorted(c["events"], key=lambda row: row["date"]))
    _connections(out, c)
    out.heading("Parallax")
    if not c["alternatives"]:
        out.paragraph("Competing explanations are pending.")
    for r in c["alternatives"]:
        out.heading("Alternative · " + t(r["id"]), 3)
        out.paragraph(t(r["text"]) + _cite(t, r))
        out.paragraph("Proposed test · " + t(r["test"]))
    out.items((("Independent review" if r["independent"] else "Self review") +
               f" · {t(r['reviewer'])} · {t(r['finding'])}" + _cite(t, r)
               for r in c["reviews"]), "No review recorded.")
    if c["next"] or review["unresolved"]:
        out.heading("Open questions")
        if review["unresolved"]:
            out.paragraph("Unresolved claim IDs · " + ", ".join(t(k) for k in review["unresolved"]))
        out.items(t(step) for step in c["next"])
    _sources(out, c["sources"])
    return out.result()


def render(c, fmt):
    """Return a private draft. The caller must keep plaintext within the trusted boundary."""
    if fmt not in FORMATS:
        raise ValueError("Choose md, txt, csv, json or html.")
    review = _review(c)
    if fmt == "html":
        from dispatch import render_html
        return render_html(c)
    if fmt == "json":
        return json.dumps({"format": "blume-draft/1", "notice": NOTICE, "audit": review,
                           "replaced_by": _corrections(c), "money": engine.money(c),
                           "watch_log": engine.watch_log(c), "case": c},
                          indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if fmt == "csv":
        return _csv(c, review)
    return _dispatch(c, review, fmt == "md")


def dossier(c, entity_id):
    """Only explicit entity links and exact payer or payee IDs qualify."""
    review = _review(c)
    entity = next((r for r in c["entities"] if r["id"] == entity_id), None)
    if entity is None:
        raise ValueError("Unknown entity ID.")
    out = _Report(True)
    _front(out, c, review, entity)
    out.paragraph("Scope is limited to direct links and exact entity IDs in payment records. "
                  "Similar names and shared source documents do not establish identity. "
                  "Review flags apply to the full case.")
    used = _connections(out, c, entity)
    _sources(out, [s for s in c["sources"] if s["id"] in used])
    return out.result()
