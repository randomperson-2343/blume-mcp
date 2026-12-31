"""Opt-in local Watch menu and background worker. No network listener or startup changes."""
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import watch as w
from privacy_cli import REMOTE, secret


def clock(x):
    return datetime.fromtimestamp(x,timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if x else "never"


def notify(count):
    # Fixed messages only. No source text, links, search terms or location in OS alerts.
    text=f"Blume Watch has {count} new or updated records. Open setup and choose 19."
    try:
        if sys.platform=="win32":
            import winsound
            winsound.MessageBeep()
            return
        if sys.platform=="darwin":
            cmd=["/usr/bin/osascript","-e",f'display notification "{text}" with title "Blume Watch"']
        elif os.path.isfile("/usr/bin/notify-send"):
            cmd=["/usr/bin/notify-send","Blume Watch",text]
        else:
            return
        subprocess.run(cmd,timeout=5,check=False,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        pass


def running(db):
    return bool(w.enabled(db) and w.value(db,"worker") and
                w.now()-int(w.value(db,"heartbeat") or 0)<160)


def worker(token):
    db=w.store()
    while w.enabled(db, token):
        count=0
        for t in w.topics(db):
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not w.enabled(db,token):
                    return
                w.put(db,"heartbeat",w.now())
            if t["active"] and t["due"]<=w.now():
                count+=w.check(db,t["id"],worker=token)
        if not w.enabled(db,token):
            return
        with db:
            w.put(db,"heartbeat",w.now())
        if count and w.value(db,"notify")=="yes":
            notify(count)
        time.sleep(5)


def start(db):
    if not any(t["active"] for t in w.topics(db)):
        print("Add or resume a watch first.")
        return
    if not w.enabled(db):
        print("Watch checks your public topics in the background while this computer is on and signed in.")
        print("Sources can log topics and IP addresses. Up to 3 requests per check and 480 a day across Watch.")
        print("Settings, records and any SEC contact stay unencrypted in ~/.blume-watch. Sharing starts off.")
        print("This is separate from your AI app’s LOCAL or ALLOW choice. Stop and revoke with option 8.")
        if input("Type START to allow scheduled checks, or Enter to cancel > ").strip()!="START":
            return
    token=secrets.token_hex(16)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if running(db):
            print("Watch is already running.")
            return
        w.put(db,"permission",w.VERSION)
        w.put(db,"worker",token)
        w.put(db,"heartbeat",0)
    flags={"creationflags":subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    try:
        job=subprocess.Popen([sys.executable,"-IBS","-X","utf8",str(Path(__file__).resolve()),"--worker",token],
                             cwd=Path.home(),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,close_fds=True,**flags)
        for _ in range(50):
            if running(db):
                print("Watch is running. You can close the terminal. After a restart, choose 19 then 7.")
                return
            if job.poll() is not None:
                break
            time.sleep(.1)
    except OSError:
        pass
    with db:
        if w.value(db,"worker")==token:
            w.stop(db)
    print("Watch could not start. Check Python and local folder access.")


def add(db,webcams=False):
    cats=list(w.CATEGORIES)
    print("Use public terms only. Never enter a home address, private name, password or key.")
    if not webcams:
        for i,k in enumerate(cats,1):
            print(f"  {i}. {w.CATEGORIES[k]}")
    choice=str(cats.index("cameras")+1) if webcams else input("Category number or Enter to go back > ").strip()
    if not choice:
        return
    if choice not in map(str,range(1,len(cats)+1)):
        raise ValueError
    k=cats[int(choice)-1]
    manager=w.adapter(k)
    print(manager.HINTS[k])
    if k=="cameras":
        print("Global search checks public webcam listings within 25 km of the first matching city.")
        print("Open-Meteo receives the place name. Wikidata receives its approximate center.")
        print("For official updates use feed followed by a code and optional road, e.g. feed fi Helsinki.")
        print("  " + "  |  ".join(key+" "+label for key,label in manager.FEEDS.items()))
        print("For London add a road or bridge. See docs/cameras.md for more examples.")
    if k=="local":
        print(w.adapter(k,"jamcam").HINTS[k])
    if k=="insiders":
        print("House disclosures are for personal research only. No commercial, credit or solicitation use.")
    query=input("Public topic > ").strip()
    if not query:
        return
    manager=w.adapter(k,query)
    manager.validate(k,query)
    source=(manager.provider(query) or manager) if k=="cameras" else manager
    print("Possible sources for this category:",", ".join(sorted(source.HOSTS)))
    minutes=int(input("Minutes between checks, 15–1440, or Enter for 60 > ").strip() or "60")
    if k=="insiders" and query.isdigit() and not contact(db):
        return
    print("Watch number",w.add(db,k,query,minutes),"saved. The first successful check sets the baseline.")
    if not running(db):
        start(db)


def contact(db):
    if w.value(db,"contact"):
        return True
    print("SEC checks require your authorized public contact. Blume saves it unencrypted and sends it to SEC only.")
    value=secret("Public name and email separated by a space, or Enter to skip > ").strip()
    if not value:
        return False
    if not re.fullmatch(r"[a-zA-Z .'-]{2,60} [a-zA-Z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", value):
        raise ValueError
    with db:
        w.put(db,"contact",value)
    return True


def status(db):
    print("\nBlume Watch   /  ", "Running" if running(db) else "Stopped",
          " /  Notifications", "on" if w.value(db,"notify")=="yes" else "off")
    for t in w.topics(db):
        n=db.execute("SELECT count(*) FROM records WHERE topic=? AND unread=1",(t["id"],)).fetchone()[0]
        print(f'  #{t["id"]}  {w.CATEGORIES[t["kind"]]}  ·  {w.clean(t["query"],150)}  ·  {w.freshness(t)}')
        print(f'      Every {t["minutes"]} min  ·  Last success {clock(t["success"])}  ·  {t["found"]} results  ·  {n} unread')
        if t["shared"]:
            print("      Shared with", w.PROFILES.get(t["shared"],"unknown"))
    print("1 Add a watch      2 Alerts          3 Browse records      4 Historical parallels")
    print("5 Check now        6 Manage watches  7 Start or resume     8 Stop and revoke")
    print("9 Camera map      10 Notifications  11 AI sharing          12 Public webcams worldwide")


def show(item):
    print(f'\n#{item["number"]}  {item["change"]}  ·  {item["date"] or "undated"}  ·  {item["grade"]}  ·  {item["source"]}')
    print(item["title"])
    if item["summary"]:
        print(item["summary"])
    print(item["url"])
    if item["id"].startswith("cam:"):
        print("Last saved change",clock(item["observed"]), "· Check the source for the current view.")
    if item["id"].startswith("tfl:JamCams_"):
        print("Status at last check", clock(item["observed"]), "· This link changes as TfL refreshes the clip.")


def browse(db,alerts):
    idx=0 if alerts else int(input("Watch number or Enter for all > ").strip() or 0)
    rows=w.items(db,topic=idx,unread=alerts,limit=50)
    if not rows:
        print("No records here yet. Check the last successful update above.")
        return
    print("Showing up to 50 saved records. Source claims need independent verification.")
    for r in rows:
        show(r)
    if alerts and input("Type READ to clear these alerts, or Enter to leave unread > ").strip()=="READ":
        with db:
            db.executemany("UPDATE records SET unread=0 WHERE num=? AND stamp=? AND data=?",
                           [(r["number"],r["observed"],raw(r)) for r in rows])


def raw(row):
    import json
    return json.dumps(w.record(row),sort_keys=True,ensure_ascii=False)


def parallels(db):
    print("Use 3 to find a record number. Add a history or archive watch for older comparisons.")
    result=w.compare(db,int(input("Record number > ")))
    show(result["current"])
    if not result["parallels"]:
        print("No supported earlier match in the saved records. Try a related historical topic.")
    for match in result["parallels"]:
        print("\nEarlier:",match["date"],match["title"],"·",match["source"])
        print(match["url"])
        print("In common:",", ".join(match["shared_terms"]))
        for key,label in [("current_only","Only in current text"),("earlier_only","Only in earlier text")]:
            print(label, ", ".join(match["differences"][key]) or "—")
        print(match["limit"])


def manage(db,action):
    idx=int(input("Watch number > "))
    t=next((x for x in w.topics(db) if x["id"]==idx),None)
    if not t:
        raise ValueError
    if action=="5":
        if not t["active"] or not w.enabled(db):
            print("Resume the watch and start monitoring first.")
            return
        print(w.check(db,idx,force=True),"changes. See status above the menu.")
    elif action=="6":
        change=input("Type PAUSE, RESUME or DELETE (deletes saved results), or Enter to cancel > ").strip().lower()
        if change in ("pause","resume","delete"):
            w.edit(db,idx,change)
            if change=="delete" and not any(x["kind"]=="insiders" and x["query"].isdigit() for x in w.topics(db)):
                with db:
                    w.put(db,"contact","")
    else:
        print("Share this watch’s public results with all chats in ONE Blume profile. The app may send them to its provider.")
        print("Queries and SEC contact are excluded, but results may reveal your interests and city.")
        for i,label in enumerate(w.PROFILES.values(),1):
            print(f"  {i}. {label}")
        selected=input("Profile number, PRIVATE to revoke or Enter to cancel > ").strip()
        if selected=="PRIVATE":
            w.edit(db,idx,"private")
        elif selected in map(str,range(1,len(w.PROFILES)+1)):
            if input("Type SHARE to allow read-only access > ").strip()=="SHARE":
                w.edit(db,idx,"share",list(w.PROFILES)[int(selected)-1])


def menu():
    if (not all(f.isatty() for f in (sys.stdin,sys.stdout,sys.stderr))
        or any(os.environ.get(k) for k in (*REMOTE,"CI","SUDO_UID","WSL_DISTRO_NAME"))
        or os.name=="posix" and (os.geteuid()==0 or os.geteuid()!=os.getuid())):
        print("Use a regular local terminal on your own computer.")
        return 2
    if os.name=="nt":
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin() or ctypes.windll.user32.GetSystemMetrics(0x1000):
            return 2
    db=w.store()
    if w.value(db,"permission") and not w.enabled(db):
        print("An earlier Watch version has permission. Type UPDATE to stop it and clear its sharing.")
        print("Saved topics and records remain. Choose 7 to restart, then 11 to share again.")
        if input("UPDATE or Enter to exit > ").strip()!="UPDATE":
            return 0
        w.stop(db)
    while True:
        status(db)
        option=input("Choose a number or Enter to close the menu > ").strip()
        try:
            if not option:
                print("Monitoring continues." if running(db) else "Monitoring is stopped.")
                return 0
            if option=="1":
                add(db)
            elif option=="12":
                add(db,webcams=True)
            elif option in ("2","3"):
                browse(db,option=="2")
            elif option=="4":
                parallels(db)
            elif option in ("5","6","11"):
                manage(db,option)
            elif option=="7":
                if any(t["active"] and t["kind"]=="insiders" and t["query"].isdigit() for t in w.topics(db)) and not contact(db):
                    continue
                start(db)
            elif option=="8":
                w.stop(db)
                print("Stopped. Sharing and saved SEC contact cleared. In-flight requests may finish. Local records remain.")
            elif option=="9":
                import watch_cameras
                watch_cameras.main()
            elif option=="10":
                print("Generic notifications when records change. Windows uses a sound. macOS and Linux use desktop notifications when available.")
                with db:
                    w.put(db,"notify","yes" if input("Type ON to enable, or Enter to disable > ").strip()=="ON" else "no")
            else:
                print("Choose a number from the menu.")
        except sqlite3.IntegrityError:
            print("That watch already exists.")
        except (ValueError,IndexError,KeyError,sqlite3.Error,OSError):
            print("Could not complete that choice. Check the number, source format and local permissions.")


if __name__=="__main__":
    try:
        if len(sys.argv)==3 and sys.argv[1]=="--worker" and re.fullmatch("[a-f0-9]{32}",sys.argv[2]):
            worker(sys.argv[2])
        elif len(sys.argv)==1:
            sys.exit(menu())
        else:
            sys.exit(2)
    except (KeyboardInterrupt,EOFError):
        pass
    except Exception:
        print("Watch stopped. Check the local storage and Python installation.")
        sys.exit(1)
