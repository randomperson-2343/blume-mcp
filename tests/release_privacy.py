"""Offline pre-release review. Never persist the operator's private list."""
import getpass
from pathlib import Path
import sys
import unicodedata
import warnings


def norm(text):
    return unicodedata.normalize("NFKC",text).casefold()


def check(root,terms):
    if not terms or not all(t.strip() for t in terms):
        raise ValueError("Enter at least one private term")
    terms=[norm(t.strip()) for t in terms]
    for file in root.rglob("*"):
        relative=file.relative_to(root)
        if {".git","node_modules","__pycache__"} & set(relative.parts):
            continue
        if file.is_symlink():
            raise ValueError("Review unexpected link in project")
        if not file.is_file():
            continue
        if file.suffix.lower() in {".zip",".tgz",".gz",".db",".sqlite3",".bak",".log"}:
            raise ValueError("Review unexpected archive, data or backup file")
        data=norm(relative.as_posix()+"\n"+file.read_text(encoding="utf-8"))
        if any(term in data for term in terms):
            raise ValueError("Private term found. Stop the release and review the checkout locally.")


if __name__=="__main__":
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        sys.exit("Use a private interactive terminal.")
    try:
        warnings.simplefilter("error",getpass.GetPassWarning)
        items=getpass.getpass("Private terms separated by commas (hidden) > ").split(",")
        check(Path(__file__).resolve().parents[1],items)
    except (Warning,ValueError,OSError,EOFError,KeyboardInterrupt):
        sys.exit("Check failed. Review your input and source files before publishing.")
    print("Checked local source files. No matches for the supplied terms.")
