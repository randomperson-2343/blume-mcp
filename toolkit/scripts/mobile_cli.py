"""Local phone review. Only the owner at a terminal may choose a file or USB device."""
import json
import os
from pathlib import Path
import secrets
import stat
import sys
from datetime import date

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import device_review
import mobile_review as guide
import phone_indicators
from privacy_cli import choose, secret, show, REMOTE

SOURCES = {
    "ios_report": "iPhone or iPad | App Privacy Report",
    "ios_backup": "iPhone or iPad | backup app inventory",
    "android_usb": "Android | USB security settings",
    "android_packages": "Android | AndroidQF packages.json",
    "ios_mvt": "iPhone | MVT findings",
    "android_mvt": "Android | MVT findings",
    "ios_guide": "iPhone | guided checks without files",
    "android_guide": "Android | guided checks without files",
}
_METRICS = {
    "indicator_matches","indicators_loaded","indicators_skipped","installed_apps",
    "camera_accesses","microphone_accesses","location_accesses","screen_recording_accesses",
    "contacts_accesses","photos_accesses","media_library_accesses","other_accesses",
    "access_intervals","unpaired_intervals","network_records","network_hits","unique_domains",
    "potential_tracking_domains","distinct_apps","accessibility_services","notification_listeners",
    "always_on_vpn","verified_boot_green","patch_age_days","package_records","unknown_install_state",
    "apk_hashes","missing_hashes","no_installer_recorded","uninstalled_matches","alerts",
    "informational","low","medium","high","critical","reports","incomplete","platform_unknown",
}
_TIPS = {
    "ios_report": "Export your App Privacy Report using Share in Settings > Privacy & Security > App Privacy Report. Use the local NDJSON file. Activity begins after you enable the report.",
    "ios_backup": "Connect your phone to a trusted computer. Use Finder or Apple Devices > General > Manage Backups. Select your local backup folder or its Info.plist. Only the app inventory at backup time is checked.",
    "android_usb": "Use your own unlocked Android phone and a trusted computer with the official Android SDK Platform Tools. Connect only one already authorized USB phone. Use an existing local ADB server. Do not enable debugging on an untrusted machine. Reads settings only. Disable USB debugging after use if safe.",
    "android_packages": "Select packages.json from your own AndroidQF acquisition. Only app metadata and recorded APK digests are checked. No APK is opened.",
    "mvt": "Select a Mobile Verification Toolkit results folder, alerts.json or a single module's detected JSON. Use the platform you actually examined. Do not select a raw phone backup.",
}


def _local_path(value):
    p = Path(value)
    if (not p.is_absolute() or not str(p).isprintable() or len(str(p)) > 4096
            or str(p).startswith(("//", "\\\\")) or ".." in p.parts or
            (os.name == "nt" and ":" in str(p)[2:])):
        raise ValueError
    return p


def _counts(obj):
    if (type(obj) is not dict or not obj or obj.keys()-_METRICS or
            any(type(n) is not int or not 0 <= n <= 2147483647 for n in obj.values())):
        raise ValueError
    return obj


def scan(source, path, indicator_file=None):
    numbers = {}
    keys = {"domains":set(), "apps":set(), "hashes":set()}
    if indicator_file is not None:
        keys, numbers = phone_indicators.load(indicator_file, source)
    if source == "ios_report":
        import phone_ios
        result = phone_ios.scan(path, keys["domains"])
        if not result["network_records"] and indicator_file:
            raise ValueError("No domain records to compare.")
    elif source == "ios_backup":
        import phone_ios
        result = phone_ios.backup(path, keys["apps"])
        if not result["installed_apps"] and indicator_file:
            raise ValueError
    elif source == "android_packages":
        result = phone_indicators.packages(path, keys["apps"], keys["hashes"])
        if indicator_file and not result["apk_hashes"]:
            if not keys["apps"]:
                raise ValueError
            numbers["indicators_loaded"] -= len(keys["hashes"])
            numbers["indicators_skipped"] += len(keys["hashes"])
    elif source == "android_usb":
        import phone_android
        result = phone_android.scan(path)
    elif source in ("ios_mvt","android_mvt"):
        import phone_mvt
        result = phone_mvt.scan(path,source.split("_")[0])
    else:
        raise ValueError
    return _counts({**result, **numbers})


def report(source, counts):
    _counts(counts)
    args = {k:v for k,v in counts.items() if k in guide.FIELDS}
    args.update(platform=source.split("_")[0],scope="self")
    advice = guide.review(args)
    steps = list(advice["steps"])
    notes = [guide.LIMIT]
    if source.endswith("_mvt"):
        notes.append("MVT output only. The original modules and indicators determine coverage. Indicator hits overlap severity counts.")
        if counts.get("platform_unknown"):
            notes.append("The report does not establish the phone platform. Verify your selection.")
        if counts.get("incomplete"):
            notes.append("Partial evidence. Additional reports may be missing.")
        if counts.get("alerts"):
            steps.insert(0,"Review the alert details in the original MVT files on this computer. Keep them out of chat.")
    elif source == "android_usb":
        notes.extend(["This checks a few settings on the current user profile. Notification access can be underreported. A zero is not proof of no access.",
                      "Always on VPN shows configuration only. Verified boot is self-reported. Missing patch and boot values are unknown."])
        if counts.get("always_on_vpn"):
            steps.insert(0,"Verify the configured VPN in Android network settings. A VPN may be intentional.")
        if counts.get("verified_boot_green") == 0:
            steps.insert(0,"Review boot state with the device vendor. A custom OS can explain this result.")
        steps.append("Disconnect the phone. If safe, disable USB debugging when finished.")
    else:
        if "indicators_loaded" not in counts:
            notes.append("No threat list supplied. Only activity or inventory was summarized. No spyware indicator comparison ran.")
        else:
            notes.append("Exact comparisons only against the supplied list. Check its source, age and coverage. Unsupported or inactive entries are skipped.")
        if source == "ios_report":
            notes.append("Intervals can cross report boundaries. Review app names and access times on the phone. Unknown domains can be ordinary services.")
        elif source == "ios_backup":
            notes.append("This inventory cannot show what an app did. Messages, photos and encrypted databases were not opened.")
        else:
            if not counts["apk_hashes"]:
                notes.append("No APK digests available. File hashes were not compared.")
            notes.append("Past and uninstalled records can match. Missing hashes limit coverage. A missing installer alone is inconclusive.")
    if counts.get("indicator_matches"):
        steps.insert(0,"Verify the match against the source and a current independent indicator list. Avoid opening suspicious links.")
    status = advice["state"]
    if status == "guidance":
        status = "review" if counts.get("always_on_vpn") or counts.get("verified_boot_green") == 0 else "limited review"
    return {"priority":status.replace("_"," "), "observations":counts, "next_steps":steps,"limits":notes}


def _folder(create=False):
    folder = Path.home()/".blume-mobile"
    if not stat.S_ISDIR(device_review._checked(folder.parent).st_mode):
        raise ValueError
    if create:
        folder.mkdir(mode=0o700, exist_ok=True)
    meta = device_review._checked(folder)
    if not stat.S_ISDIR(meta.st_mode) or (os.name == "posix" and
            (meta.st_uid != os.getuid() or meta.st_mode & 0o077)):
        raise ValueError
    return folder


def _read_saved(file, source):
    saved = json.loads(device_review._small_file(file, 8192))
    if (type(saved) is not dict or set(saved) != {"source","date","counts"} or saved["source"] != source
            or type(saved["date"]) is not str or date.fromisoformat(saved["date"]).isoformat() != saved["date"]):
        raise ValueError
    _counts(saved["counts"])
    return saved


def save(source, counts):
    if source not in SOURCES or source.endswith("_guide"):
        raise ValueError
    folder = _folder(True)
    key = source+".json"
    dest = folder/key
    try:
        _read_saved(dest,source)
    except FileNotFoundError:
        pass
    data = {"source":source,"date":date.today().isoformat(),"counts":_counts(counts)}
    tmp = folder/(secrets.token_hex(12)+".tmp")
    fd = os.open(tmp,os.O_WRONLY | os.O_EXCL | os.O_CREAT | getattr(os,"O_BINARY",0),0o600)
    try:
        with os.fdopen(fd,'w',encoding="utf-8") as f:
            json.dump(data,f,ensure_ascii=True,sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def compare(source, counts):
    if source not in SOURCES:
        raise ValueError
    try:
        old = _read_saved(_folder()/(source+".json"),source)
    except FileNotFoundError:
        return None
    before = old["counts"]
    changes = {k:v-before[k] for k,v in _counts(counts).items() if k in before and v != before[k]}
    return {"previous_check":old["date"],"changes":changes or "No changes in shared counts.",
            "coverage_changed":"Yes" if before.keys()!=counts.keys() else "Not established",
            "note":"Compare only the same device, time window and source. Counts cannot establish which apps changed. Indicator lists may differ."}


def _guide(platform):
    args = {"scope":"self","platform":platform}
    options = ["retaliation_risk","provider_warning","unknown_tracker","unexpected_sharing",
               "unexpected_sensor_access", "unknown_profile" if platform == "ios" else "play_protect_alert",
               "general instructions"]
    key = choose("What do you want to check?",options)
    if key in guide.FIELDS:
        args[key] = True
    result = guide.review(args)
    show({"next_steps":result["steps"],"limits":[guide.LIMIT],"official_links":result["links"]})


def _run(source):
    if source.endswith("_guide"):
        _guide(source.split("_")[0])
        return
    print(_TIPS["mvt" if source.endswith("_mvt") else source])
    usb = source=="android_usb"
    print("The path is hidden. Use a fully local, unsynced file on a trusted drive. Never enter a password.")
    target = secret("Full path to platform-tools/adb or adb.exe > " if usb else "Full path to your local input > ")
    if not target:
        return
    path = _local_path(target)
    extra = None
    if source in ("ios_report","ios_backup","android_packages"):
        print("Optional. Compare with a trusted local STIX2 indicator bundle. Without it this is a summary only.")
        print("Publisher catalog   https://github.com/mvt-project/mvt-indicators/blob/main/indicators.yaml")
        value = secret("Indicator file path or Enter to skip > ")
        if value:
            extra = _local_path(value)
    print("If saved, the last summary for this check type will also appear for comparison.")
    if input("Type CHECK to confirm this is your device or export > ") != "CHECK":
        return
    counts = scan(source,path,extra)
    print("\nBlume   /   "+SOURCES[source])
    show(report(source, counts))
    try:
        prior = compare(source,counts)
    except (ValueError, OSError, RecursionError):
        print("Scan finished. Could not read the previous summary. No changes saved.")
        return
    if prior:
        show(prior)
    print("\nOptional. SAVE keeps or replaces a plaintext summary in ~/.blume-mobile for this check type.")
    print("Only counts, check type and date are stored. Use one phone per type for comparisons.")
    if input("Type SAVE or Enter to finish without saving > ") == "SAVE":
        try:
            save(source,counts)
            print("Saved local summary.")
        except (OSError, ValueError):
            print("Scan finished. The summary could not be saved.")


def main():
    if (not all(x.isatty() for x in (sys.stdin,sys.stdout,sys.stderr))
            or any(os.environ.get(k) for k in (*REMOTE,"WSL_DISTRO_NAME","SUDO_UID","CI"))):
        print("Use a regular interactive terminal on your own computer.")
        return 2
    if sys.platform == "win32":
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin() or ctypes.windll.user32.GetSystemMetrics(0x1000):
            return 2
    elif os.geteuid()==0 or os.getuid()!=os.geteuid():
        return 2
    print("\nBlume   /   Mobile Security Scan")
    print("Use only your own phone and records. Keep private exports out of chat.")
    print(guide.SAFETY)
    while True:
        try:
            selected = choose("Choose a phone check. Enter exits.",list(SOURCES.values()))
        except InterruptedError:
            return 0
        except ValueError:
            print("Choose a number from the menu.")
            continue
        try:
            source = next(k for k,v in SOURCES.items() if v == selected)
            _run(source)
        except InterruptedError:
            continue
        except Exception:
            if source.endswith("_mvt"):
                print("A missing or empty alerts file cannot confirm a successful scan. Check MVT output and coverage.")
            print("Check incomplete. No safety conclusion. Verify your selection, local permissions, input format and any indicator list.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError,KeyboardInterrupt):
        sys.exit(0)
    except Exception:
        print("Phone check stopped. No safety conclusion.")
        sys.exit(1)
