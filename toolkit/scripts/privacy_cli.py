"""Interactive local self-review. This file is never dispatched by the MCP server."""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import warnings
from datetime import date

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import footprint
import device_review

REMOTE = ("SSH_CLIENT", "SSH_CONNECTION", "SSH_TTY", "CODESPACES", "CODEX_CLOUD",
          "GITHUB_ACTIONS", "REMOTE_CONTAINERS", "CLOUD_SHELL", "COLAB_RELEASE_TAG", "WSL_INTEROP")


def secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def broker_hints(text):
    """Only known URL hosts from the export. No network access or user-controlled output."""
    providers = {"truthfinder.com": "peopleconnect", "intelius.com": "peopleconnect",
                 "instantcheckmate.com": "peopleconnect", "ussearch.com": "peopleconnect",
                 "lexisnexis.com": "lexisnexis"}
    seen = set()
    for m in re.finditer(r"""(?i)(?<![a-z0-9.+-])https?://([a-z0-9.-]{1,253})(?::[0-9]{1,5})?(?=[/?#\s,"'<>]|$)""", text):
        host = m[1].lower().rstrip(".")
        for domain, provider in providers.items():
            if host == domain or host.endswith("." + domain):
                seen.add(domain)
    links = []
    for key in sorted({providers[d] for d in seen}):
        label, url = footprint._LINKS[key]
        links.append({"label": label, "url": url})
    return {"recognized_domains": sorted(seen), "official_options": links}


def local_text_matches(path, term):
    """Count literal matches in one export chosen locally. Never return any row or query."""
    if (not isinstance(term, str) or (term and (not term.isprintable() or not 4 <= len(term.strip()) <= 180))
            or not path.is_absolute() or path.suffix.lower() not in {".csv", ".txt", ".json", ".jsonl"}
            or path.anchor.startswith(("//", "\\\\")) or ".." in path.parts
            or (os.name == "nt" and ":" in str(path)[2:])):
        raise ValueError
    raw = device_review._small_file(path, 8 * 1024 * 1024)
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError
    return {**broker_hints(text), "literal_matches": text.casefold().count(term.strip().casefold()) if term else None,
            "limits": ["Checks five known URL domains only. Domain mentions and literal matches are independent. Neither proves collection, exposure or a relationship to the user."]}


def umber_finch_check(path):
    """Check a single desktop file for a public indicator without executing it."""
    name = path.name.lower()
    marker = b"umber-finch.bin"
    if (name not in ("app.asar", "umber-finch.bin") or not str(path).isprintable()
            or (os.name == "nt" and ":" in str(path)[2:])):
        raise ValueError
    info = device_review._checked(path)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= 512 * 1024**2):
        raise ValueError
    by_name = name == "umber-finch.bin"
    found = by_name
    if not by_name:
        flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(os.open(path, flags), "rb") as f:
            current = os.fstat(f.fileno())
            if not os.path.samestat(info, current) or current.st_size != info.st_size:
                raise ValueError
            left, tail = info.st_size, b""
            while left:
                block = f.read(min(65536, left))
                if not block:
                    raise ValueError
                combined = tail + block.lower()
                if marker in combined:
                    found = True
                    break
                tail = combined[-(len(marker)-1):]
                left -= len(block)
            after = os.fstat(f.fileno())
            if (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
                raise ValueError
    evidence = ("The selected file name matches the published marker." if by_name else
                "The archive contains the published file name." if found else
                "No matching text in this archive. Other files and earlier versions were not checked.")
    return {"marker_found": found, "evidence": evidence,
            "limits": ["This checks a name only. A match cannot establish that code ran, accessed your data or sent it anywhere.",
                       "A missing marker cannot rule out tracking or previous activity."],
            "next_steps": ["If safe, record the installed version and compare it with official release notes. Check for updates from a trusted source.",
                           "If you suspect targeted monitoring, use a trusted second device and seek specialist help before changing files."]}


def show(obj):
    for key, value in obj.items():
        if value is None or value == []:
            continue
        print("\n" + key.replace("_", " ").capitalize())
        if isinstance(value, dict):
            for k, v in value.items():
                print("  " + k.replace("_", " "), v)
        elif isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict):
                    print("  " + entry["label"] + "  " + entry["url"])
                else:
                    print("  •", entry)
        else:
            print(" ", value)


def choose(title, options):
    print("\n" + title)
    for i, key in enumerate(options, 1):
        print(f"  {i}. {key.replace('_', ' ')}")
    val = input("Number or Enter to go back > ").strip()
    if not val:
        raise InterruptedError
    if val not in {str(n) for n in range(1, len(options)+1)}:
        raise ValueError
    return options[int(val)-1]


def identity():
    category = choose("What would you like to review?", list(footprint._PROVIDERS))
    providers = footprint._PROVIDERS[category]
    item = {"scope": "self", "category": category}
    if providers:
        item["provider"] = choose("Provider or service", ["general", *providers])
    return item


def ledger(create=False):
    folder = Path.home() / ".blume-privacy"
    if create:
        folder.mkdir(mode=0o700, exist_ok=True)
    info = device_review._checked(folder)
    if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and
            (info.st_uid != os.getuid() or info.st_mode & 0o077)):
        raise PermissionError
    return folder


def check_record(row):
    if not isinstance(row, dict) or set(row)-set(footprint.REVIEW_SCHEMA) or "as_of" in row:
        raise ValueError
    result = footprint.review(dict(row, as_of=date.today().isoformat()))
    if result["state"] == "safety_first":
        raise ValueError
    return result


def save_record(row, code=None):
    check_record(row)
    folder = ledger(True)
    key = code or secrets.token_hex(5)
    if not re.fullmatch("[a-f0-9]{10}", key):
        raise ValueError
    dest = folder / (key + ".json")
    if code is None:
        tmp = dest
    else:
        device_review._checked(dest)
        tmp = folder / (secrets.token_hex(12) + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(row, f, sort_keys=True, ensure_ascii=True, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        if code is not None:
            os.replace(tmp, dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return key


def records():
    try:
        folder = ledger()
    except FileNotFoundError:
        return []
    items = []
    for path in folder.iterdir():
        if not re.fullmatch("[a-f0-9]{10}\\.json", path.name):
            continue
        if len(items) >= 1000:
            raise ValueError
        row = json.loads(device_review._small_file(path, 2048))
        result = check_record(row)
        items.append((path.stem, row, result))
    return sorted(items, key=lambda x: (x[2]["next_check"], x[0]))


def tracker():
    print("Optional local reminders only. No automated monitoring or submissions.")
    entries = records()
    for code, row, status in entries:
        print(code, row["category"], row.get("provider","general"), status["state"], "Next check", status["next_check"])
    code = input("Type NEW or a reminder ID, or Enter to go back > ").strip()
    if not code:
        return
    today = date.today().isoformat()
    if code == "NEW":
        code = None
        row = identity()
        if row["category"] == "monitoring":
            show(footprint.plan(row))
            return
        row["first_found"] = input("First seen YYYY-MM-DD or Enter for today > ").strip() or today
    else:
        previous = {key:row for key,row,_ in entries}
        if code not in previous:
            raise ValueError
        row = dict(previous[code])
    action = choose("Record the latest event", ["review only", "request submitted", "response received", "independent check", "forget reminder"])
    if action == "forget reminder":
        if code and input("Delete this local reminder only? Type FORGET > ") == "FORGET":
            (ledger() / (code + ".json")).unlink()
            print("Local reminder deleted.")
        return
    if action == "request submitted":
        row["requested_on"] = input("Date sent YYYY-MM-DD or Enter for today > ").strip() or today
        row["response"] = "pending"
    elif action == "response received":
        if "requested_on" not in row:
            print("Record when you sent the request first.")
            return
        row["response"] = choose("Provider response", footprint.REVIEW_SCHEMA["response"]["enum"])
    elif action == "independent check":
        if row.get("observation") == "absent" and row["checked_on"] < today:
            row["last_clear"] = row["checked_on"]
        row["checked_on"] = today
        row["observation"] = choose("Is it still present?", ["present","absent","uncertain"])
    result = check_record(row)
    show({k:v for k,v in result.items() if k not in ("privacy","scope")})
    print("\nOptional. Store category, provider, dates and status only in ~/.blume-privacy.")
    print("This reminder is plain text on this computer. Anyone with access to your account could read it.")
    if input("Type SAVE to keep this reminder or Enter to discard > ") == "SAVE":
        print("Saved reminder", save_record(row, code))


def main():
    if (len(sys.argv) != 1 or not sys.stdin.isatty() or not sys.stdout.isatty()
            or any(os.environ.get(k) for k in REMOTE)):
        print("Open a terminal on your own computer to use the privacy menu.")
        return 2
    print("Blume   /   Personal privacy\nUse only your own device and records.")
    print("If someone could retaliate, pause and use a safer device. Changes and scans can be noticed.")
    options = ["privacy and removal plan", "local reminders", "review this computer", "check one local export"]
    if sys.platform == "linux":
        options.append("scan one file or folder with installed ClamAV")
    indicator = "check one desktop app file for the Umber Finch marker"
    options.append(indicator)
    options.append("Mobile Security Scan")
    while True:
        try:
            try:
                option = choose("Choose a check. Enter exits.", options)
            except InterruptedError:
                return 0
            if option == options[0]:
                args = identity()
                if args["category"] == "search":
                    args["source_status"] = choose("Original page", ["unknown","live","changed","gone"])
                show(footprint.plan(args))
            elif option == options[1]:
                tracker()
            elif option == options[3]:
                print("Use one local UTF-8 .txt, .csv, .json or .jsonl export up to 8 MiB. Both inputs are hidden.")
                print("Never enter a password, recovery key or government ID. Only the count will appear.")
                path = Path(secret("Full local file path > "))
                show(local_text_matches(path,secret("Your own email or alias, at least four characters, or Enter for broker domains only > ")))
            elif option == "Mobile Security Scan":
                import mobile_cli
                mobile_cli.main()
            elif option == indicator:
                print("Choose your own app.asar archive or umber-finch.bin file, up to 512 MiB.")
                print("Only the name or a reference is checked. No code runs and nothing is uploaded.")
                target = secret("Full local file path, hidden > ")
                if target and input("Type CHECK to continue > ") == "CHECK":
                    show(umber_finch_check(Path(target)))
            else:
                print("Read local security settings and browser extension permissions. No raw records will be displayed.")
                target = None
                if option != options[2]:
                    print("Also scan a chosen local target with ClamAV. The scan can take two minutes.")
                    target = secret("Full local file or folder path, hidden > ").strip()
                    if not target:
                        continue
                if input("Type CHECK to continue > ") == "CHECK":
                    show(device_review.run_local(target))
        except InterruptedError:
            continue
        except (ValueError, OSError, RuntimeError, getpass.GetPassWarning, RecursionError):
            print("Check unavailable. Confirm your choices, dates and local permissions. Use a regular user terminal.")
        except (EOFError, KeyboardInterrupt):
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        sys.exit(0)
    except Exception:
        print("Privacy review stopped.")
        sys.exit(1)
