"""Public ownership disclosure notices. A filing is not evidence of wrongdoing.

SEC CIK searches require the caller's SEC contact policy for both SEC hosts.
House PTRs are a separate official index for personal, noncommercial research.
"""
from datetime import date
import io
import json
import re
import unicodedata
from xml.etree import ElementTree as ET
import zipfile

HOSTS = {"data.sec.gov", "www.sec.gov", "disclosures-clerk.house.gov"}
HINTS = {"insiders": "SEC company CIK (public contact required) or House filings, e.g. house 2026 CA"}
_HOUSE = re.compile(r"house (20[0-9]{2})(?: ([A-Za-z]{2}[0-9]{2}|[A-Za-z][A-Za-z .'-]{0,59}))?", re.I | re.ASCII)
_CIK = re.compile(r"[0-9]{1,10}")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
# Only remove a known display transform to request the actual ownership XML.
_PRIMARY = re.compile(r"(?:xslF345X[0-9]{1,4}/)?([A-Za-z0-9_-][A-Za-z0-9_.-]{0,158}\.xml)", re.I | re.ASCII)
_FORMS = {"3": "Initial holdings", "4": "Ownership changes", "5": "Annual ownership report"}
_CODES = {
    "P": "Purchase", "S": "Sale", "A": "Grant, award or other acquisition",
    "D": "Disposition to issuer", "F": "Exercise price or tax payment",
    "M": "Exercise or conversion", "G": "Gift", "J": "Other (see notes)",
    "I": "Discretionary transaction", "C": "Conversion", "X": "Exercise",
    "O": "Exercise", "E": "Expiration", "H": "Expiration or cancellation",
    "W": "Inheritance or similar transfer", "Z": "Transfer into or out of trust",
    "K": "Equity swap or hedge", "U": "Tender in change of control",
}


def _require(condition):
    if not condition:
        raise ValueError("Unexpected disclosure format. Check the original filing.")


def validate(category, query):
    if category == "insiders" and isinstance(query, str):
        if _CIK.fullmatch(query) and int(query):
            return
        match = _HOUSE.fullmatch(query)
        if match and 2012 <= int(match[1]) <= date.today().year:
            return
    raise ValueError("Use a 1–10 digit SEC CIK or house YEAR with an optional state, district or surname.")


def _text(value, size=100):
    _require(isinstance(value, str))
    clean = "".join(" " if unicodedata.category(c).startswith("C") else c for c in value[:size*4])
    return " ".join(clean.split())[:size]


def _xml(raw, expected):
    _require(isinstance(raw, bytes) and 0 < len(raw) <= (6 << 20))
    text = raw.decode("utf-8-sig")
    _require("\x00" not in text and not re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I))
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("Invalid disclosure XML.") from None
    # Some versions qualify all fields with the same XML namespace.
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    _require(root.tag == expected)
    return root


def _house(year, term, get):
    # Filter locally. Neither a name nor a district is sent to the Clerk.
    base = "https://disclosures-clerk.house.gov/public_disc"
    raw = get(f"{base}/financial-pdfs/{year}FD.zip")
    _require(isinstance(raw, bytes) and 0 < len(raw) <= (2 << 20))
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = [m for m in archive.infolist() if m.filename == year + "FD.xml"]
            _require(len(members) == 1 and members[0].file_size <= (6 << 20))
            root = _xml(archive.read(members[0]), "FinancialDisclosure")
    except (zipfile.BadZipFile, RuntimeError, OSError, EOFError):
        raise ValueError("Cannot read House disclosure index.") from None
    term = (term or "").strip()
    district = bool(re.fullmatch(r"[A-Z]{2}(?:[0-9]{2})?", term))
    records = {}
    _require(len(root) and len(root) <= 25000)
    for row in root:
        _require(row.tag == "Member" and row.findtext("FilingType"))
        if row.findtext("FilingType") != "P":
            continue
        state = _text(row.findtext("StateDst"), 8)
        last = _text(row.findtext("Last"))
        if term and not (state.startswith(term) if district else last.casefold() == term.casefold()):
            continue
        name = (_text(row.findtext("First", "")) + " " + last).strip()
        doc = row.findtext("DocID", "")
        filed = row.findtext("FilingDate", "")
        _require(last and re.fullmatch(r"[0-9]{1,12}", doc) and row.findtext("Year") == year
                 and re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", filed))
        mm, dd, yyyy = map(int, filed.split("/"))
        stamp = date(yyyy, mm, dd).isoformat()
        records[doc] = {
            "id": f"house:{year}:{doc}", "date": stamp,
            "title": f"House periodic transaction report • {name} ({state})",
            "url": f"{base}/ptr-pdfs/{year}/{doc}.pdf",
            "summary": "Filing date only. Read the report for transaction dates, asset names, "
                       "owner and amount ranges. A disclosure alone does not establish misconduct.",
            "source": "U.S. House Clerk • periodic transaction index", "grade": "official", "partial": True,
        }
    return sorted(records.values(), key=lambda r: (r["date"], r["id"]), reverse=True)[:100]


def _value(node, path, size=72):
    return _text(node.findtext(path + "/value", ""), size) or "unspecified"


def _number(node, path):
    val = _value(node, path)
    return val if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", val) else "unspecified"


def _line(row, kind):
    label = "Derivative" if row.tag.startswith("derivative") else "Security"
    security = _value(row, "securityTitle")
    if kind == "holding":
        held = _number(row, "postTransactionAmounts/sharesOwnedFollowingTransaction")
        return f"{label} • {security} • holding {held}"
    code = _text(row.findtext("transactionCoding/transactionCode", ""), 12)
    action = _CODES.get(code, "Review filing")
    when = _value(row, "transactionDate", 20)
    units = _number(row, "transactionAmounts/transactionShares")
    price = _number(row, "transactionAmounts/transactionPricePerShare")
    side = _value(row, "transactionAmounts/transactionAcquiredDisposedCode")
    side = {"A": "acquired", "D": "disposed"}.get(side, "direction unspecified")
    return (f"{when} • {action} ({code or '?'}) • {label} • {security} • "
            f"{units} {side} • reported unit price {price}")


def _ownership(raw, cik, form):
    root = _xml(raw, "ownershipDocument")
    _require(root.findtext("documentType") == form)
    issuer = _text(root.findtext("issuer/issuerName"))
    symbol = _text(root.findtext("issuer/issuerTradingSymbol", ""), 24)
    issuer_id = root.findtext("issuer/issuerCik", "")
    _require(issuer and _CIK.fullmatch(issuer_id) and int(issuer_id))
    owners = []
    owner_ids = set()
    for node in root.findall("reportingOwner/reportingOwnerId"):
        owner = _text(node.findtext("rptOwnerName"))
        owner_id = node.findtext("rptOwnerCik", "")
        _require(owner and _CIK.fullmatch(owner_id) and int(owner_id))
        owners.append(owner)
        owner_ids.add(int(owner_id))
    _require(owners and (cik == int(issuer_id) or cik in owner_ids))
    owner_text = ", ".join(owners[:3])
    if len(owners) > 3:
        owner_text += f" and {len(owners)-3} more"
    details = [f"Issuer: {issuer} ({symbol or 'no ticker'}). Reporting owner(s): {owner_text}."]
    if form.endswith("/A"):
        details.append("Amendment. Compare with the original before adding any figures.")
    tx = (root.findall("nonDerivativeTable/nonDerivativeTransaction") +
          root.findall("derivativeTable/derivativeTransaction"))
    held = (root.findall("nonDerivativeTable/nonDerivativeHolding") +
            root.findall("derivativeTable/derivativeHolding"))
    _require(form[0] != "3" or not tx)
    details.append(f"{len(tx)} transaction rows, {len(held)} holding rows. "
                   "Read footnotes and ownership terms. Disclosure does not imply misconduct.")
    shown = 0
    for row in tx + held:
        line = _line(row, "holding" if row.tag.endswith("Holding") else "transaction")
        if len("\n".join(details)) + len(line) > 1700:
            break
        details.append(line)
        shown += 1
    if shown < len(tx) + len(held):
        details.append(f"Showing {shown} of {len(tx)+len(held)} rows. See the filing for the rest.")
    return issuer, "\n".join(details)


def _sec(cik, get):
    raw = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    _require(isinstance(raw, bytes) and 0 < len(raw) <= (8 << 20))
    data = json.loads(raw)
    _require(isinstance(data, dict) and _CIK.fullmatch(str(data.get("cik"))) and int(data["cik"]) == cik)
    filings = data.get("filings")
    _require(isinstance(filings, dict) and isinstance(filings.get("recent"), dict))
    recent = filings["recent"]
    columns = [recent.get(k) for k in ("form", "accessionNumber", "filingDate", "primaryDocument")]
    _require(all(isinstance(c, list) for c in columns) and len({len(c) for c in columns}) == 1
             and len(columns[0]) <= 25000)
    matches = {}
    for form, accession, filed, primary in zip(*columns):
        if form not in ("3", "4", "5", "3/A", "4/A", "5/A"):
            continue
        _require(isinstance(accession, str) and _ACCESSION.fullmatch(accession)
                 and isinstance(filed, str) and date.fromisoformat(filed).isoformat() == filed)
        _require(accession not in matches)
        matches[accession] = (filed, form, primary)
    results = []
    # Submissions are newest first. Keep their original order on ties by filing date.
    for accession in sorted(matches, key=lambda a: matches[a][0], reverse=True)[:100]:
        filed, form, primary = matches[accession]
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
        title = f"SEC Form {form} • {_FORMS[form[0]]}"
        if form.endswith("/A"):
            title += " (amendment)"
        item = {
            "id": "sec:" + accession, "date": filed,
            "url": f"{base}/{accession}-index.html", "title": f"{title} • CIK {cik}",
            "source": "SEC EDGAR", "grade": "official", "partial": True,
        }
        reason = "Only the newest two filings receive transaction details per check."
        if len(results) < 2:
            doc = _PRIMARY.fullmatch(primary) if isinstance(primary, str) else None
            reason = "Ownership details unavailable or unverified."
            if doc:
                try:
                    xml = get(f"{base}/{doc[1]}")
                    issuer, summary = _ownership(xml, cik, form)
                except (ValueError, OSError, RuntimeError, TimeoutError):
                    pass
                else:
                    item.update(title=f"{title} • {issuer}", summary=summary, partial=False)
        if item["partial"]:
            item["summary"] = f"Filing index only. {reason} Check the original before drawing conclusions."
        results.append(item)
    return results


def fetch(category, query, get):
    validate(category, query)
    match = _HOUSE.fullmatch(query)
    if match:
        return _house(match[1], match[2], get)
    return _sec(int(query), get)
