"""Stateless privacy advice. The MCP dispatch table contains no device or file operations."""
from blume_mcp import _tool
import device_review
import footprint
import mobile_review

TOOLS = [
    _tool("privacy_plan",
          "Plan a self-audit or removal from an approved category. No personal details. "
          "Returns guidance only. Nothing is submitted.",
          footprint.PLAN_REQUIRED, **footprint.PLAN_SCHEMA),
    _tool("exposure_review",
          "Review your own removal timeline from categories and dates only. No identifiers, URLs or records. "
          "This does not check the internet or save a case.",
          footprint.REVIEW_REQUIRED, **footprint.REVIEW_SCHEMA),
    _tool("device_review",
          "Explain anonymous device signals you choose to supply. No device access. "
          "Use the local privacy menu to check a device. Findings cannot identify an attacker.",
          device_review.SCHEMA.get("required", ()), **device_review.SCHEMA["properties"]),
    _tool("mobile_review",
          "Explain anonymous phone findings or walk through iOS or Android safety checks. "
          "No file or device access. Use setup option 18 locally for a scan. No identifiers.",
          ["scope", "platform"], **mobile_review.FIELDS),
]
TOOLS[-2]["inputSchema"]["minProperties"] = 1
BY_NAME = {tool["name"]: tool for tool in TOOLS}
EXAMPLES = {"blume_privacy_plan": footprint.PLAN_EXAMPLE,
            "blume_exposure_review": footprint.REVIEW_EXAMPLE,
            "blume_device_review": device_review.EXAMPLE,
            "blume_mobile_review": mobile_review.EXAMPLE}
_ACTIONS = {"blume_privacy_plan": footprint.plan,
            "blume_exposure_review": footprint.review,
            "blume_device_review": device_review.review,
            "blume_mobile_review": mobile_review.review}


def evaluate(name, arguments):
    schema = BY_NAME[name]["inputSchema"]
    fields = schema["properties"]
    if (type(arguments) is not dict or not arguments or arguments.keys()-fields.keys()
            or not set(schema["required"]) <= arguments.keys()):
        raise ValueError("Bad privacy request")
    for key, v in arguments.items():
        field = fields[key]
        if field["type"] == "boolean":
            ok = type(v) is bool
        elif field["type"] == "integer":
            ok = type(v) is int and field.get("minimum", 0) <= v <= field.get("maximum", 1000000)
        elif field["type"] == "string":
            ok = type(v) is str and 0 < len(v) <= 80 and v.isascii() and v.isprintable()
        else:
            ok = False
        if not ok or ("enum" in field and v not in field["enum"]):
            raise ValueError("Bad privacy signal")
    return _ACTIONS[name](dict(arguments))
