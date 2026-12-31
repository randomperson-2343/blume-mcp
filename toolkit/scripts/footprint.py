"""Stateless, self-only footprint guidance. No searches, storage or account changes."""
from datetime import date, timedelta
import re


def _enum(*choices):
    return {"type": "string", "enum": list(choices)}


_PROVIDERS = {
    "audit": (),
    "source": (),
    "search": ("google", "bing"),
    "broker": ("lexisnexis", "california_drop", "optoutprescreen", "peopleconnect"),
    "ai": ("chatgpt", "gemini"),
    "account": ("google", "apple", "microsoft"),
    "monitoring": (),
}
_BASE = {
    "scope": _enum("self"),
    "category": _enum(*_PROVIDERS),
    "provider": _enum("general", *sorted({p for providers in _PROVIDERS.values() for p in providers})),
    "safety": _enum("routine", "suspected_monitoring", "stalking", "immediate_danger"),
}
PLAN_SCHEMA = {
    **_BASE,
    "source_status": {**_enum("unknown", "live", "changed", "gone"),
                      "description": "For search only. Status of the original page, not its search result."},
}
PLAN_REQUIRED = ["scope", "category"]
PLAN_EXAMPLE = {"scope": "self", "category": "search", "provider": "google", "source_status": "changed"}


def _day(description):
    return {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            "minLength": 10, "maxLength": 10, "description": description + " (YYYY-MM-DD)."}


REVIEW_SCHEMA = {
    **_BASE,
    "first_found": _day("First observation of this issue"),
    "as_of": _day("Date of this review"),
    "requested_on": _day("Most recent request, if submitted"),
    "response": {**_enum("pending", "accepted", "denied", "verification_needed"),
                 "description": "Only with requested_on. Acceptance does not prove resolution."},
    "checked_on": _day("Latest independent check. Requires observation"),
    "observation": {**_enum("present", "absent", "uncertain"),
                    "description": "Did the concern persist on checked_on?"},
    "last_clear": _day("Previous check when the issue was absent, before checked_on"),
    "recheck_days": {"type": "integer", "minimum": 1, "maximum": 180, "default": 30,
                     "description": "Personal reminder interval, never a service or legal deadline."},
}
REVIEW_REQUIRED = ["scope", "category", "first_found", "as_of"]
REVIEW_EXAMPLE = {"scope": "self", "category": "broker", "first_found": "2026-01-01",
                  "requested_on": "2026-01-02", "last_clear": "2026-01-20",
                  "checked_on": "2026-02-20", "observation": "present", "as_of": "2026-02-20"}


def _require(condition):
    if not condition:
        raise ValueError("Use only self, supported category and provider choices, and consistent calendar dates. Omit private details.")


def _validate(args, schema, required):
    _require(type(args) is dict and len(args) <= len(schema) and all(k in args for k in required))
    dates = {}
    for key, value in args.items():
        _require(type(key) is str and key in schema)
        rule = schema[key]
        if "enum" in rule:
            _require(type(value) is str and value in rule["enum"])
        elif rule["type"] == "integer":
            _require(type(value) is int and rule["minimum"] <= value <= rule["maximum"])
        else:
            _require(type(value) is str and len(value) == 10 and re.fullmatch(rule["pattern"], value))
            try:
                dates[key] = date.fromisoformat(value)
            except ValueError:
                raise ValueError("Use a valid calendar date in YYYY-MM-DD format.") from None
            _require(dates[key].year < 9999)
    _require(args.get("provider", "general") in ("general", *_PROVIDERS[args["category"]]))
    _require("source_status" not in args or args["category"] == "search")
    return dates


# URLs are constants. No query strings contain information from the caller.
_LINKS = {
    "find": ("Google Results about you", "https://support.google.com/websearch/answer/12719076?hl=en"),
    "google": ("Google personal information removal", "https://support.google.com/websearch/answer/9673730?hl=en"),
    "refresh": ("Google Refresh Outdated Content", "https://support.google.com/webmasters/answer/7041154?hl=en"),
    "bing": ("Report a Bing result", "https://www.microsoft.com/digitalsafety/report-a-concern"),
    "bing_refresh": ("Bing Content Removal", "https://www.bing.com/webmasters/tools/contentremoval"),
    "brokers": ("FTC people search opt-outs", "https://consumer.ftc.gov/articles/what-know-about-people-search-sites-sell-your-information"),
    "peopleconnect": ("PeopleConnect Suppression Center", "https://suppression.peopleconnect.us/login"),
    "lexisnexis": ("LexisNexis state privacy choices", "https://consumer.risk.lexisnexis.com/privacy"),
    "california_drop": ("California DROP eligibility and request", "https://privacy.ca.gov/drop/"),
    "optoutprescreen": ("US prescreened credit and insurance offers", "https://www.optoutprescreen.com/"),
    "chatgpt": ("ChatGPT Data Controls", "https://help.openai.com/en/articles/7730893-data-controls-in-chatgpt"),
    "portal": ("OpenAI Privacy Portal", "https://privacy.openai.com/"),
    "gemini": ("Gemini History settings", "https://support.google.com/gemini/answer/13278892?hl=en"),
    "gemini_privacy": ("Gemini privacy and feedback", "https://support.google.com/gemini/answer/13594961?hl=en"),
    "devices": ("Google devices and sessions", "https://support.google.com/accounts/answer/3067630?hl=en"),
    "secure": ("Secure your Google account", "https://support.google.com/accounts/answer/6294825?hl=en"),
    "apple": ("Apple Account devices", "https://support.apple.com/en-us/102649"),
    "microsoft": ("Microsoft recent activity", "https://support.microsoft.com/en-us/accounts-billing/security/what-is-the-recent-activity-page"),
    "breach": ("Have I Been Pwned", "https://haveibeenpwned.com/"),
    "fraud": ("US identity theft recovery", "https://www.identitytheft.gov/"),
    "spyware": ("FTC stalkerware guidance", "https://consumer.ftc.gov/articles/stalkerware-what-know"),
    "safety": ("US stalking safety planning", "https://www.thehotline.org/resources/stalking-safety-planning/"),
    "targeted": ("Verify an Apple threat notification and find expert help", "https://support.apple.com/en-us/102174"),
    "sharing": ("Apple Safety Check overview", "https://support.apple.com/guide/personal-safety/what-is-safety-check-ips8f999254d/web"),
}


def _links(*keys):
    return [{"label": _LINKS[key][0], "url": _LINKS[key][1]} for key in keys]


def _result(args):
    return {"category": args["category"], "provider": args.get("provider", "general"),
            "scope": "self", "actions_taken": [],
            "privacy": "Guidance only. Blume did not search, send, save, schedule or change anything. "
                       "Your agent may retain this chat. Never share names, locations, URLs, account IDs or secrets here."}


def _safety(args):
    risk = args.get("safety", "routine")
    if risk == "routine" and args["category"] != "monitoring":
        return None
    steps = [
        "If you are in immediate danger, move to safety if possible and contact local emergency services from a safe device.",
        "Use a different, trusted device before opening links or reaching out. Activity here may be visible to someone monitoring you.",
        "Contact a trusted advocate to make a safety plan. Changing passwords, removing software, blocking access or resetting a device could alert someone or destroy evidence.",
        "If safe, preserve original messages, dates and incident details somewhere the other person cannot access. Avoid confronting them.",
        "For a suspected targeted attack, verify any threat notification directly with the provider on a trusted device. Seek expert help before resetting anything. A device check cannot identify a government, vendor or individual responsible.",
        "Account sharing and location access can also explain unusual activity. A qualified specialist can help you check your own device when safe. These signs cannot prove spyware.",
    ]
    if risk == "stalking":
        steps.insert(2, "For escalating threats or repeated unwanted contact, seek help from a victim advocate or local authorities when safe. Do not wait for a recheck.")
    return {**_result(args), "state": "safety_first", "steps": steps,
            "links": _links("safety", "spyware", "sharing", "targeted"), "next_check": None}


_SOURCE = ("Please review [page or record reference] about me. Please remove or redact [field category] "
           "and confirm what changed. What secure verification method and review options are available?")
_BROKER = ("I am requesting suppression of my own listing [listing reference]. Please opt me out of sale "
           "and sharing, and delete eligible records where available. Please confirm the scope and any exceptions.")
_SEARCH = ("Please review [result URL] showing my [information category]. The source page is [current status]. "
           "Please consider removing or refreshing this result and explain the outcome.")
_AI = ("Please review personal information about me appearing in [response reference]. Please explain "
       "the available correction or removal process and any limits on its scope.")


def plan(args):
    """Return a prioritized checklist for the user to carry out personally."""
    _validate(args, PLAN_SCHEMA, PLAN_REQUIRED)
    urgent = _safety(args)
    if urgent:
        return urgent
    result = _result(args)
    category, provider = result["category"], result["provider"]
    steps, links = [], []
    template = None

    def include(name):
        return provider in ("general", name)

    if category == "audit":
        steps.extend([
            "Use your own trusted browser. Review your public profiles while signed out. Check old posts, shared files, public calendars and location sharing.",
            "If comfortable sharing a query with a search engine, check your own name and aliases separately. Review matching pages yourself before requesting changes.",
            "Optionally check your own email directly at Have I Been Pwned. This shares it with that service. A match records an exposure, not proof someone signed in.",
            "Keep a private local log for each source, separate from this conversation. Prioritize account access, then public contact or location details, then copies and search results.",
            "Choose account, source, broker, search or ai for targeted controls. If someone may be monitoring you, pause and choose monitoring on a safer device.",
        ])
        links.extend(["devices", "find", "breach", "brokers", "chatgpt", "gemini"])
    elif category == "source":
        steps.extend([
            "Check the original page while signed out if safe. For your own posts, review visibility and sharing settings first.",
            "If another site publishes your information, use its verified privacy or correction channel. Ask about redaction if the record must remain public.",
            "Keep the response privately. Check the original again and track each search engine separately. Copies may remain elsewhere.",
        ])
        links.extend(["google", "brokers"])
        template = _SOURCE
    elif category == "search":
        status = args.get("source_status", "unknown")
        if status in ("unknown", "live"):
            steps.append("Check the originating page if safe. If it still shows your information, request correction there first or in parallel with an eligible privacy report.")
            if include("google"):
                links.extend(["find", "google"])
            if include("bing"):
                links.append("bing")
        if status != "live":
            steps.append("Only after the original changes or disappears, request a refresh of any stale result still displaying the old information.")
            if include("google"):
                links.append("refresh")
            if include("bing"):
                links.append("bing_refresh")
        steps.append("Check each search result and the source separately. Delisting affects discovery in that engine. It leaves the original page and other copies untouched.")
        template = _SEARCH
    elif category == "broker":
        steps.append("Confirm the listing is yours. Start on the broker’s official privacy page. Select suppression, opt-out or deletion as appropriate and keep the confirmation privately.")
        links.append("brokers")
        if include("lexisnexis"):
            links.append("lexisnexis")
            steps.append("Check the LexisNexis state options for eligibility. An opt-out of sale or sharing and a deletion request have different effects.")
        if include("peopleconnect"):
            links.append("peopleconnect")
            steps.append("For Intelius, TruthFinder, Instant Checkmate and US Search, review PeopleConnect’s suppression options. Read the verification and retention terms before entering details. Check each result after the request.")
        if include("california_drop"):
            links.append("california_drop")
            steps.append("California residents can check DROP for participating data brokers. Review exceptions and track the request there.")
        if include("optoutprescreen"):
            links.append("optoutprescreen")
            steps.append("OptOutPrescreen covers eligible US prescreened credit and insurance offers only. It does not remove a people-search listing.")
        steps.append("Recheck the same listing periodically. A new record can appear even after suppression. Track each broker and original public record separately.")
        if provider != "optoutprescreen":
            template = _BROKER
    elif category == "ai":
        if include("chatgpt"):
            links.extend(["chatgpt", "portal"])
            steps.append("In personal ChatGPT settings, open Data Controls and turn off Improve the model for everyone if desired. Review voice sharing separately. For personal data in responses, use the OpenAI Privacy Portal.")
        if include("gemini"):
            links.extend(["gemini", "gemini_privacy"])
            steps.append("For a personal Gemini account, review History and consider turning it off for future chats or using temporary chats. Work or school controls may differ.")
        steps.append("Avoid submitting feedback with sensitive chats. Training preferences do not erase prior training, stored history, memories, or public source material. Review each separately.")
        template = _AI
    elif category == "account":
        steps.extend([
            "If someone could retaliate when access changes, pause. Use the monitoring plan on a safer device.",
            "On a trusted device, review your email account first. Compare signed-in devices, sessions and recent activity with your own use. Multiple sessions alone do not prove compromise.",
            "For access you know is unauthorized, use the provider’s security process promptly. Check recovery methods, forwarding rules and connected apps. Secure your account with a unique password and multifactor authentication and sign out unknown sessions when safe.",
            "For suspected identity misuse in the US, consult IdentityTheft.gov. Never send anyone your password, one-time codes or recovery keys.",
        ])
        if include("google"):
            links.extend(["devices", "secure"])
        links.extend(p for p in ("apple", "microsoft") if include(p))
        links.append("fraud")
    if template:
        result["draft_only"] = template
        steps.append("Fill placeholders privately on the verified provider’s form. Use the minimum necessary information and review before submitting. No removal or response time is guaranteed.")
    return {**result, "steps": steps, "links": _links(*links)}


def review(args):
    """Evaluate one user-maintained record as of a supplied date, never a live lookup."""
    dates = _validate(args, REVIEW_SCHEMA, REVIEW_REQUIRED)
    first, now = dates["first_found"], dates["as_of"]
    requested, checked, clear = (dates.get(k) for k in ("requested_on", "checked_on", "last_clear"))
    _require(all(first <= d <= now for d in dates.values()))
    _require(("observation" in args) == bool(checked))
    _require("response" not in args or requested is not None)
    _require(clear is None or (checked is not None and clear < checked))
    urgent = _safety(args)
    if urgent:
        return urgent

    response = args.get("response", "pending" if requested else "none")
    observation = args.get("observation", "unchecked")
    recurrence = bool(clear and observation == "present")
    current = checked and (not requested or checked >= requested)
    interval = args.get("recheck_days", 30)
    anchor = max(d for d in (first, requested, checked) if d)
    due = anchor + timedelta(days=interval)
    if current and observation == "absent":
        state = "absent_at_check"
        action = "Keep the dated result privately and check again. Absence at one check cannot establish permanent removal."
    elif response == "verification_needed":
        state = "verification_needed"
        action = "Go directly to the verified provider portal. Confirm the request is genuine before supplying any information."
    elif response == "denied":
        state = "review_denial"
        action = "Review the reason and any available appeal or correction channel. Keep your earlier reference private."
    elif current and recurrence:
        state = "reappeared"
        action = "Compare the latest occurrence with the private earlier record. If it is the same issue, ask the provider to reopen it."
    elif current and observation == "present":
        state = "still_present"
        action = "Check the provider’s status and follow up through its verified channel." if requested else "Use the plan for this category to address the confirmed issue."
    elif response == "accepted":
        state = "verify_outcome"
        action = "Independently recheck the same source. An accepted request alone does not confirm the change."
    elif current:
        state = "uncertain"
        action = "Repeat the check safely. Mark the result uncertain until you can verify it."
    elif requested:
        state = "request_pending"
        action = "Keep the confirmation and check the provider’s stated process before following up."
    else:
        state = "needs_action"
        action = "Start with the plan for this category. Save any confirmation outside this chat."
    if state not in ("absent_at_check", "request_pending"):
        due = now
    return {**_result(args), "state": state, "response": response, "observation": observation,
            "recurrence": recurrence, "days_since_found": (now-first).days,
            "days_since_request": (now-requested).days if requested else None,
            "next_check": max(now, due).isoformat(), "due_now": due <= now,
            "days_past_personal_reminder": max(0, (now-due).days), "next_step": action,
            "limits": "This is a personal check-in based on supplied signals, not a deadline, independent verification or scheduled monitoring. Keep one private log per issue."}
