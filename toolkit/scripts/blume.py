"""Blume offline operator and optional guarded read-only MCP launcher."""
from __future__ import annotations
import argparse
import getpass
import json
import logging
import os
import sys
sys.dont_write_bytecode = True
import warnings
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from uuid import uuid4
from engine import (GROUPS, MODES, STATUS, apply, audit, compare, money, new_case, registry,
                    require, search, watch_log, canonical)
from privacy import guard, isolated
import vault
import documents

def say(value):
    guard()
    print(value if isinstance(value,str) else json.dumps(value,indent=2,ensure_ascii=False))

def ask(label,optional=False):
    guard()
    value=input(label+"  ").strip()
    guard()
    if not value and not optional: raise ValueError("No input")
    return value

def yn(label):
    while True:
        answer=ask(label+" [yes/no]",True).casefold()
        if answer in ("yes","no"): return answer=="yes"
        say("Type yes or no to continue. Press Ctrl+C to cancel.")

def secret(confirm=False):
    guard()
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        pw=getpass.getpass("Vault passphrase  ")
        if confirm:
            require(len(pw.strip())>=16,"Use 16 or more characters")
            require(pw==getpass.getpass("Repeat passphrase  "),"Passphrases did not match")
    guard()
    return pw

def localpath(s):
    p=Path(s.strip('"').strip("'")).expanduser()
    if str(p).startswith(('//','\\\\')) or p.is_symlink(): raise ValueError("Use a direct local file path")
    return p.absolute()

def uid():
    return "r"+uuid4().hex[:14]

def preflight():
    guard()
    if not (sys.stdin.isatty() and sys.stdout.isatty()): raise PermissionError("Start manually in a private local terminal")
    say("blume.   Local casework\nUse a dedicated offline device and an encrypted, unsynced drive. Disable remote tools, cloud history, backup, model fallback and telemetry. Keep the environment offline even after closing it.")
    if not yn("Have you isolated this session and verified every model and helper stays local?"):
        raise PermissionError("Session cancelled")

def data_file():
    return localpath(ask("Local file"))

def vault_file(create=False):
    p=localpath(ask("New vault path" if create else "Vault path"))
    if p.suffix!='.blume': p=Path(str(p)+".blume")
    require(not p.is_symlink() and (not create or not p.exists()),"Choose a fresh local path")
    return p

def append_source(c,watch=None):
    path=data_file()
    title=ask("Source title")
    publisher=ask("Publisher")
    origin=ask("Original reporting or record family")
    when=ask("Source date YYYY-MM-DD or blank if unknown",True)
    url=ask("Canonical public URL if known or leave blank",True)
    s=documents.as_source(path,uid(),title,publisher,origin,when,url)
    patch=dict(revision=c['revision'],sources=[s],action="Imported a document")
    if watch:
        patch.update(checks=[dict(id=uid(),watch=watch,source=s["id"],checked=date.today().isoformat())],action="Compared a local snapshot")
    return patch

def append_packet(c):
    from evidence_packet import as_source
    guard()
    path=data_file()
    title=ask("Source title")
    origin=ask("Original record family (not the collector)")
    when=ask("Publication or record date YYYY-MM-DD, blank if unknown",True)
    if not yn("Verify and import the separately collected public record? Preserve its original packet offline."):
        return None
    s=as_source(path,uid(),title,origin,when,confirm_ocr=yn)
    if s["kind"]=="public social records":
        from social_import import extract
        extract({"sources":c["sources"]+[s]})
    return dict(revision=c["revision"],sources=[s],action="Imported verified public collection packet")

def append_social(c):
    from social_import import convert,encode,extract
    from engine import digest
    guard()
    fmt=ask("Public format [4chan, x, reddit, youtube, facebook, instagram, mastodon, bluesky, csv, json]").lower()
    scope=ask("Board slug" if fmt=="4chan" else "Mastodon.social status ID") if fmt in ("4chan","mastodon") else ""
    captured=ask("Capture time with timezone or blank to use the input",True)
    prefix=ask("Unique capture label for repeated imports, or blank",True)
    path=data_file()
    require(path.is_file() and not path.is_symlink(),"Choose a regular public evidence file")
    if not yn("Confirm authorized public records only, with no private messages, secrets or personal contact details. Import?"):return
    with path.open("rb") as f:raw=f.read(8000001)
    guard()
    try:
        if fmt in ("facebook","instagram"):
            from forum_import import meta_rows
            rows=meta_rows(raw,fmt,captured,prefix)
        else:rows=convert(raw,fmt,scope,captured,prefix)
    except Exception:raise ValueError("Invalid social import. Check format, times, identifiers and bounds.") from None
    say(f"Validated {len(rows)} observations. Retain the original separately.")
    if not yn("Save these observations to this vault?"):return
    s=dict(id=uid(),title=ask("Source title"),origin=ask("Original record family"),
           publisher="4chan" if fmt=="4chan" else ask("Publisher"),date=ask("Source date or blank",True),
           url=rows[0]["url"] if fmt=="4chan" else "",retrieved=date.today().isoformat(),file_sha256=digest(raw),
           kind="public social records",text=encode(rows))
    extract({"sources":c["sources"]+[s]})
    return dict(revision=c["revision"],sources=[s],action="Imported authorized public post observations")

def append_forensic(c):
    from forensics import as_source
    guard()
    mode=ask("Local media type [image, pdf, video]").lower()
    require(mode in ("image","pdf","video"),"Unknown media type")
    path=data_file()
    title=ask("Source observation title")
    publisher=ask("Original publisher")
    origin=ask("Original source family")
    when=ask("Source date YYYY-MM-DD or blank if unknown",True)
    url=ask("Canonical public URL or blank",True)
    ocr=mode!="video" and yn("Run optional offline English OCR on this file?")
    if not yn("Inspect the selected local file with trusted offline decoders?"):
        return None
    s=as_source(path,uid(),title,publisher,origin,when,url,mode,ocr)
    return dict(revision=c["revision"],sources=[s],action="Imported local forensic observation")

def typed(c,g):
    patch=dict(revision=c["revision"],action="Added a record")
    if g=="claim":
        r=dict(id=uid(),text=ask("Claim"),reason=ask("Reason and limitations"),
               status=ask("Status ["+", ".join(STATUS)+"]"),evidence=[])
        while True:
            sid=ask("Source ID or blank when done",True)
            if not sid: break
            r["evidence"].append(dict(source=sid,quote=ask("Exact passage"),locator=ask("Locator, e.g. p. 1")))
        prev=ask("Claim to correct or blank",True)
        if prev: r["replaces"]=prev
        patch["claims"]=[r]
    elif g=="lead":
        patch["next"]=c["next"]+[ask("Next lead")]
    elif g=="watch":
        patch["watches"]=[dict(id=uid(),label=ask("Watch label"),owner=ask("Single responsible local host"),query=ask("What should change?"))]
    elif g=="review":
        patch["reviews"]=[dict(id=uid(),reviewer=ask("Reviewer"),finding=ask("Counterevidence and finding"),source=ask("Source ID"),
              independent=yn("Did a separate reviewer evaluate the evidence independently?"),scope=str(c['revision']))]
    elif g=="alternative":
        patch["alternatives"]=[dict(id=uid(),text=ask("Competing explanation"),test=ask("What would distinguish it?"))]
    elif g=="summary": patch["summary"]=ask("Updated summary")
    elif g=="mode": patch["mode"]=ask("Mode ["+", ".join(MODES)+"]")
    elif g=="attempt": patch["attempts"]=[dict(id=uid(),text=ask("Attempt"),outcome=ask("Outcome"),date=date.today().isoformat())]
    return patch

def unique(pairs):
    o={}
    for k,v in pairs:
        require(k not in o,"Duplicate key")
        o[k]=v
    return o

def read_patch():
    p=data_file()
    require(p.is_file() and 0<p.stat().st_size<32_000_000,"Invalid change file")
    data=json.loads(p.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)
    require(isinstance(data,dict) and not data.get("reviews"),"Record reviews directly")
    return data

def export(c):
    from exports import render, dossier
    require(c["privacy"]=="private","A sealed case stays in the vault")
    fmt=ask("Draft format [html, md, txt, json, csv, dossier]")
    require(fmt in ("html","md","txt","json","csv","dossier"),"Unknown format")
    out=dossier(c,ask("Entity ID")) if fmt=="dossier" else render(c,fmt)
    path=localpath(ask("New local output path")).with_suffix("."+("md" if fmt=="dossier" else fmt))
    say(audit(c))
    if not yn("This unencrypted draft can contain evidence. Save only to a protected offline drive?"): return
    guard()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8",newline="") as f: f.write(out)
    say("Draft saved. Keep offline.")

HELP="""Read    overview | list | find | audit | money | replay | diff | compare
Add     source | packet | batch | social | forensics | claim | alternative | review | summary | lead | attempt | mode | patch
Watch   watch | check | changes
Output  export | quit    ·    Each change saves automatically."""
def overview(c):
    return {k:c[k] for k in ("title","privacy","mode","revision","question","summary","next")}|{"counts":audit(c)["counts"]}

def session(path,pw,rows,token):
    say(overview(rows[-1]));say(HELP)
    while True:
        try:
            c=rows[-1]; cmd=ask("blume >").lower(); patch=None
            if cmd in ("quit","q","exit"): return
            if cmd=="overview": say(overview(c))
            elif cmd=="audit": say(audit(c))
            elif cmd=="changes": say(watch_log(c))
            elif cmd=="money": say(money(c) if c['transactions'] else "No financial evidence recorded.")
            elif cmd=="find": say(search(c,ask("Text")))
            elif cmd=="list":
                g=ask("Collection ["+", ".join(GROUPS)+", history]")
                require(g in GROUPS+("history",),"Unknown collection")
                if g=="sources":
                    say([{k:v for k,v in entry.items() if k!="text"} for entry in c[g]])
                    sid=ask("Source ID for full text or blank",True)
                    if sid: say([r["text"] for r in c[g] if sid==r["id"]])
                else: say(c[g])
            elif cmd in ("replay","diff"):
                say([x["revision"] for x in rows])
                n=int(ask("Earlier revision"))
                earlier=next((v for v in rows if v["revision"]==n),None)
                require(earlier,"Revision unavailable")
                say(earlier if cmd=="replay" else compare(earlier,c))
            elif cmd=="compare":
                require(c["privacy"]=="private","Sealed case")
                if yn("Compare file text fingerprints with a second private case for this request only?"):
                    other,_=vault.read(vault_file(),secret())
                    say(compare(c,other[-1],consent=True))
                    del other
            elif cmd=="export": export(c)
            elif cmd=="source": patch=append_source(c)
            elif cmd=="forensics": patch=append_forensic(c)
            elif cmd=="packet": patch=append_packet(c)
            elif cmd=="batch":
                from import_batch import batch_patch
                patch=batch_patch(c,localpath(ask("Local public run directory")),uid,yn,say)
            elif cmd=="social": patch=append_social(c)
            elif cmd=="check":
                say(c["watches"]); wid=ask("Watch ID")
                require(any(w["id"]==wid for w in c["watches"]),"Unknown watch")
                patch=append_source(c,wid)
            elif cmd=="patch": patch=read_patch()
            elif cmd in ("claim","alternative","lead","summary","mode","watch","review","attempt"): patch=typed(c,cmd)
            else: say(HELP)
            if patch is not None:
                updated=apply(c,patch)
                if cmd=="patch":
                    from social_import import extract
                    extract(updated)
                    say(compare(c,updated))
                    if not yn("Apply this local change set?"): continue
                guard()
                token=vault.save(path,pw,updated,expected=token)
                rows.append(updated)
                say("Saved revision "+str(updated["revision"]))
                if cmd=="check": say(watch_log(updated)[-1])
        except PermissionError: raise
        except (ValueError,TypeError,KeyError,IndexError,OSError,ImportError,ArithmeticError,RecursionError) as e:
            say(str(e) if type(e) is ValueError and len(str(e))<90 and not any(x in str(e) for x in ("'",'"',"\n","\r")) else "Operation declined. Check the file, fields, dependencies and revision.")

def case_command(command):
    preflight()
    if command=="open":
        path=vault_file(); pw=secret()
        rows,token=vault.read(path,pw)
    else:
        privacy="sealed" if yn("Seal this case permanently? Exports, cross-case comparison and MCP will be disabled.") else "private"
        say("Policy selected · "+privacy.upper()+(". Local operator only." if privacy=="sealed" else ". Explicit local draft export and read-only local MCP available."))
        path=vault_file(True)
        pw=secret(True)
        if command=="bill":
            rows=documents.bill(data_file(),privacy,checkpoints=True)
        else:
            rows=[new_case(ask("Title"),ask("Question"),privacy)]
        token=None
        for c in rows:
            guard()
            token=vault.save(path,pw,c,expected=token)
        say("Encrypted vault saved. Keep a separate encrypted backup.")
    session(path,pw,rows,token)

def bridge():
    """No credentials over stdio. The local operator unlocks one snapshot in a separate OS dialog."""
    guard()
    import tkinter as tk
    from tkinter import filedialog, simpledialog, messagebox
    root=tk.Tk()
    root.withdraw()
    try:
        ok=messagebox.askyesno("blume.   Offline review",
            "Release one private snapshot to this local host? Only approve a session YOU started. Verify the local model, logs, tools and network isolation first. Never approve a connected client.",default="no",parent=root)
        if not ok: return
        path=filedialog.askopenfilename(parent=root,title="Local private snapshot",filetypes=[("Blume",".blume")])
        if not path: return
        pw=simpledialog.askstring("blume.","Vault passphrase",show="*",parent=root)
        if not pw: return
        guard()
        rows,_=vault.read(localpath(path),pw)
        c=rows[-1]
        del rows,pw
        guard()
        if c["privacy"]!="private": return
    finally:
        root.destroy()
    from blume_mcp import serve
    guard()
    serve(c,guard)

def main():
    logging.disable(logging.CRITICAL)
    p=argparse.ArgumentParser(description="blume.  Offline investigation tools. Never type a case into a connected model.")
    p.add_argument("command",choices=("doctor","catalog","new","open","bill","bridge"),default="doctor",nargs="?")
    args=p.parse_args()
    if args.command=="doctor":
        print("blume.  0.4.1 Public collection and offline analysis")
        print("Adapter check     ", "No active link detected. Operator verification required." if isolated() else "BLOCKED or unknown. Methods only.")
        print("Source directory  ",len(registry("",200)))
        for mod in ("cryptography","pypdf","tkinter"):
            print(f"{mod:18}","available" if find_spec(mod) else "missing")
        from forensics import capabilities
        for label,available in capabilities().items():
            print(f"{label:18}","available" if available else "optional / missing")
        print("No model routing, automatic downloads, spending or telemetry.")
        return
    if args.command=="catalog":
        print("Use only broad resource types on connected systems.")
        for row in registry(input("Directory query  "),200):
            print(row['id'],row['name'],"·",row['url'],"\n ",row['lookup'],"\n ",row['limits'])
        return
    if args.command=="bridge":
        try: bridge()
        except Exception: return 2
    else: case_command(args.command)

if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt,EOFError):
        sys.exit(0)
    except PermissionError:
        sys.exit("Stopped. Verify a local interactive terminal, offline isolation and file permissions.")
    except ImportError:
        sys.exit("A local dependency is missing. Run doctor before using case tools.")
    except Exception:
        sys.exit("Operation declined. Check the source, permissions, vault format and passphrase. No data sent.")
