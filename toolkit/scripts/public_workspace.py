"""Construct a new ephemeral ledger from inline public records only.

No deserialization of saved cases, path arguments, retrieval or vault access.
The caller owns the returned snapshot and only swaps it in after validation.
"""

import engine
import social_import

MAX_BYTES = 48 * 1024
MAX_ROWS = 100


def _object(properties, required=()):
    return dict(type="object", properties=properties, required=list(required),
                additionalProperties=False)


def _array(item, maximum=MAX_ROWS):
    return dict(type="array", items=item, maxItems=maximum)


TEXT = {"type": "string"}
IDENTIFIER = dict(TEXT, maxLength=64, description="Unique ID starting with a letter.")
DATE = dict(TEXT, description="ISO calendar date, YYYY-MM-DD.")
STAMP = dict(TEXT, description="Timestamp with UTC offset, e.g. 2026-01-01T00:00:00Z.")
CITATION = _object({"source": IDENTIFIER, "quote": TEXT, "locator": TEXT},
                    ("source", "quote", "locator"))


def _row_schema(group):
    required, optional = [s.split() for s in engine.FIELDS[group]]
    fields = {field: TEXT for field in required + optional}
    fields["id"] = IDENTIFIER
    for field in ("date", "checked", "retrieved"):
        if field in fields:
            fields[field] = DATE
    if group == "sources":
        required = ["text"]
        fields["text"] = dict(TEXT, description=(
            "Inline public text. For drive analysis use the JSON text of an authorized "
            "public or synthetic blume-drive/1 manifest. No file paths."))
        fields["url"] = dict(TEXT, description="Optional public citation, never fetched.")
    elif group == "transactions":
        fields["kind"] = dict(TEXT, enum=["employee", "pac", "corporate", "other"])
        fields["cents"] = dict(type="integer", description="Signed USD cents, negative for refunds.")
    elif group == "claims":
        fields["status"] = dict(TEXT, enum=list(engine.STATUS))
        fields["evidence"] = _array(CITATION)
    elif group == "reviews":
        fields["independent"] = {"type": "boolean"}
        fields["scope"] = dict(TEXT, description="Omit to reference the supplied records.")
    return _object(fields, ["id"] + required)


def _post_schema():
    fields = {k: TEXT for k in sorted(social_import.FIELDS)}
    for key in ("links", "tags", "refs", "mentions", "media"):
        fields[key] = _array(TEXT, 32)
    for key in ("at", "edited", "captured"):
        fields[key] = STAMP
    fields["visibility"] = dict(TEXT, enum=["public"])
    fields["metrics"] = _object({k: {"type": "integer"} for k in
                                ("likes", "replies", "quotes", "reposts", "views", "score", "bookmarks")})
    return _object(fields, ("platform", "post_id", "key", "at"))


SCHEMA = _object({
    "title": TEXT, "question": TEXT, "summary": TEXT,
    **{g: _array(_row_schema(g)) for g in engine.GROUPS},
    "posts": _array(_post_schema()),
})
SCHEMA["description"] = (
    "Replace this process's in-memory workspace with public or synthetic records only. "
    "Use {} to clear it. No secrets, private leads, local paths or vaults. "
    "Limit 48 KiB and 100 rows per collection. Posts use source ID PublicPosts. "
    "Sources require just id and text. Use the same IDs in linked records."
)


def empty_case():
    # The engine's non-sealed in-memory ledger type is called "private".
    # This always constructs an empty ledger. No input chooses a case or privacy mode.
    return engine.new_case("Public workspace", "What do these public records show?")


def _build(data):
    engine.require(type(data) is dict and data.keys() <= SCHEMA["properties"].keys(),
                   "Unknown public workspace fields")
    engine.require(len(engine.canonical(data).encode("utf-8")) <= MAX_BYTES, "Workspace too large")
    for name in (*engine.GROUPS, "posts"):
        rows = data.get(name, [])
        engine.require(type(rows) is list and len(rows) <= MAX_ROWS
                       and all(type(row) is dict for row in rows), "Invalid record list")

    case = empty_case()
    for field in ("title", "question", "summary"):
        if field in data:
            case[field] = data[field]
    engine.validate(case)
    patch = {name: data[name] for name in engine.GROUPS if data.get(name) and name != "reviews"}
    sources = []
    for row in data.get("sources", []):
        if row.get("url"):
            social_import.link(row["url"])
        sources.append({"date": "", "url": "", "title": row["id"],
                        "publisher": "Unspecified", "origin": "Unresolved", **row})
    if data.get("posts"):
        sources.append(dict(id="PublicPosts", title="Supplied public posts", date="", url="",
                            publisher="Unspecified", origin="Unresolved", kind="public social records",
                            text=social_import.encode(data["posts"])))
    if sources:
        engine.require(len(sources) <= MAX_ROWS, "Too many sources")
        patch["sources"] = sources
    if patch:
        case = engine.apply(case, dict(revision=0, action="Supplied public records", **patch))
    if data.get("reviews"):
        reviews = [{"scope": str(case["revision"]), **row} for row in data["reviews"]]
        case = engine.apply(case, dict(revision=case["revision"], action="Supplied review records",
                                       reviews=reviews))
    # Validate normalized and embedded social records together, including duplicate keys.
    engine.require(len(social_import.extract(case)) <= MAX_ROWS, "Too many public posts")
    return case


def from_public_data(data):
    """Build a new validated public snapshot. Never include submitted values in errors."""
    try:
        return _build(data)
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError, AttributeError,
            IndexError, OSError):
        raise ValueError("Invalid public records. Check the schema, sizes, IDs and citations.") from None
