"""Shared Reading Room rules. No network, model or case access."""
import re

BASE = "https://www.cia.gov/readingroom/docs/"
NOTE = "One CIA PDF URL (Reading Room or Center for the Study of Intelligence) or CIA-RDP file ID. Search manually. No automated searches or FOIA submissions."
# Restrict quoted punctuation to filename characters used by the Reading Room.
_PDF = re.compile(r"https://www\.cia\.gov/(?:readingroom/docs|resources/csi/static)/"
                  r"[a-zA-Z0-9_-](?:[a-zA-Z0-9_.(),~-]|%(?:20|28|29|2[Cc]|27|5[BbDd])){0,245}\.[Pp][Dd][Ff]")
_ID = re.compile(r"CIA-RDP[0-9]{2}[A-Z0-9]{0,36}(?:-[A-Z0-9]{1,36}){0,4}-[0-9]", re.ASCII | re.I)

def pdf_url(value):
    """Resolve only a known filename pattern. Never follow a link or search."""
    if not isinstance(value, str) or len(value) > 1000:
        return None
    if _ID.fullmatch(value):
        value = BASE + value.upper() + ".pdf"
    else:
        value = re.sub(r"#page=[1-9][0-9]{0,4}\Z", "", value)
    return value if _PDF.fullmatch(value) else None

def valid_pdf(raw):
    return raw.startswith(b"%PDF-") and raw[-1024:].rstrip().endswith(b"%%EOF")
