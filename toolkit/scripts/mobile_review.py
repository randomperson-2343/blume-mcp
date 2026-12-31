"""Stateless mobile guidance. Does not import any phone reader or read files."""
_COUNT = {"type":"integer", "minimum":0, "maximum":2147483647}
_BOOL = {"type":"boolean"}
FIELDS = {
    "scope":{"type":"string","enum":["self"]},
    "platform":{"type":"string","enum":["ios","android"]},
    **{k: _COUNT for k in ("indicator_matches","alerts","high","critical","potential_tracking_domains",
                           "accessibility_services","notification_listeners","patch_age_days")},
    **{k: _BOOL for k in ("unknown_profile","unexpected_sensor_access","unexpected_sharing",
                          "provider_warning","unknown_tracker","retaliation_risk","play_protect_alert")}
}
EXAMPLE = {"scope":"self","platform":"ios","unexpected_sharing":True}
SAFETY = "If someone might retaliate, use a trusted second device to make a safety plan before changing access, scanning or removing anything."
LIMIT = "A match is a lead. No result can rule out hidden tracking or spyware, prove who acted or confirm data was sent."
IOS = ("On iPhone with iOS 16 or later use Settings > Privacy & Security > Safety Check > Manage Sharing & Access. "
       "On iPad, review your Apple Account devices, Find My location sharing and app permissions separately.")
ANDROID = "Open Play Store > profile > Play Protect to check apps. Review Settings > Security & privacy > Privacy dashboard."
HELP = "If targeted, preserve the original evidence privately and seek qualified help from a safer device before resetting the phone."
LINKS = {
    "ios": ["https://support.apple.com/guide/personal-safety/use-safety-check-ips2aad835e1/web",
            "https://support.apple.com/en-us/102188", "https://support.apple.com/en-us/102174",
            "https://support.apple.com/en-us/119874"],
    "android": ["https://support.google.com/android/answer/2812853",
                "https://support.google.com/android/answer/13530434",
                "https://support.google.com/android/answer/13658562"]
}


def review(args):
    if (type(args) is not dict or args.keys()-FIELDS.keys() or args.get("scope") != "self"
            or args.get("platform") not in ("ios","android")):
        raise ValueError
    for k,v in args.items():
        if FIELDS[k] is _COUNT and (type(v) is not int or not 0 <= v <= _COUNT["maximum"]):
            raise ValueError
        if FIELDS[k] is _BOOL and type(v) is not bool:
            raise ValueError
    ios = args["platform"] == "ios"
    incompatible = ({"accessibility_services","notification_listeners","patch_age_days","play_protect_alert"}
                    if ios else {"potential_tracking_domains","unknown_profile"})
    if args.keys() & incompatible:
        raise ValueError
    if "alerts" in args and args.get("high",0)+args.get("critical",0) > args["alerts"]:
        raise ValueError
    steps, get = [], args.get
    state = "guidance"
    if get("retaliation_risk"):
        return {"state":"safety_first","steps":[SAFETY, HELP],
                "links":["https://consumer.ftc.gov/articles/stalkerware-what-know"],
                "limits":[LIMIT],"actions_taken":[]}
    if any(get(k) for k in ("indicator_matches","high","critical","provider_warning","play_protect_alert")):
        state = "priority_review"
        if get("provider_warning"):
            steps.append("Verify the warning by opening your account directly on a trusted device. Avoid links in the message.")
        steps.append(HELP)
    if get("unknown_tracker"):
        steps.append("If you feel unsafe, go somewhere safe. Save the alert and map if safe to do so. A tag alert concerns a physical item. "
                     + ("Review Find My > Items > Unknown Items Detected with You." if ios else
                        "Review Settings > Safety & emergency > Unknown tracker alerts."))
    if get("unexpected_sharing"):
        steps.append("Check who can see your location, shared accounts and signed-in devices. Sharing can explain tracking without malware.")
    if get("unexpected_sensor_access"):
        steps.append("Compare camera, microphone and location access times with your own activity. Check permissions for unfamiliar use.")
    if get("unknown_profile"):
        steps.append("Check Settings > General > VPN & Device Management. Confirm work or school management with the administrator before any changes.")
    if get("potential_tracking_domains"):
        steps.append("Review the matching domains in App Privacy Report. A domain flag does not establish that personal information was tracked.")
    if get("accessibility_services") or get("notification_listeners"):
        steps.append("Check which services have Accessibility or Notification access on the phone. Legitimate assistive apps can need these permissions.")
    if get("patch_age_days",0)>90:
        steps.append("The reported security patch date is over 90 days old. Check for vendor updates. This reminder is not a compromise verdict.")
    if get("alerts") or steps:
        if state == "guidance":
            state = "review"
    steps.append(IOS if ios else ANDROID)
    if ios:
        steps.append("Settings > Privacy & Security > App Privacy Report shows activity recorded after you enable it.")
    return {"state":state, "steps":steps, "links":LINKS[args["platform"]],
            "limits":[LIMIT,"Only supplied signals were considered. This review does not connect to a phone."],
            "actions_taken":[]}
