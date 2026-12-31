"""Local Watch state and scheduled public checks. No inbound connections."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

CATEGORIES = {
    "insiders":"Insider transactions and House disclosures",
    "cyber":"Cyber incidents and security advisories",
    "world":"World events, conflicts and trade",
    "local":"Neighborhood news and weather alerts",
    "cia":"CIA documents",
    "archives":"Declassified operations and archives",
    "history":"Historical parallels",
    "cameras":"Public webcams worldwide",
}
PROFILES = {"desktop":"ChatGPT desktop / Codex", "hermes":"Hermes", "opencode":"OpenCode",
            "cursor":"Cursor", "vscode":"VS Code", "gemini":"Gemini CLI", "antigravity":"Antigravity",
            "pi":"Pi", "qwen":"Qwen Code", "openclaw":"OpenClaw", "lmstudio":"LM Studio", "bionic":"Bionic",
            "jan":"Jan", "goose":"goose", "vibe":"Mistral Vibe", "manual":"Manual setup", "llmster":"Bionic headless"}
DAILY = 480
MAX_RECORDS = 500
MAX_WATCHES = 24
VERSION = "0.7.1"


def adapter(category, query=""):
    if category=="cameras":
        import watch_worldcams as provider
    elif category == "local" and query.partition(" ")[0].lower()=="jamcam":
        import watch_london as provider
    elif category == "insiders":
        import watch_insiders as provider
    elif category in ("cia", "archives", "history"):
        import watch_history as provider
    elif category in ("cyber", "world", "local"):
        import watch_public as provider
    else:
        raise ValueError("Unknown category")
    return provider


def clean(text, limit):
    if not isinstance(text, str):
        raise ValueError("Expected text")
    return " ".join("".join(c if unicodedata.category(c)[0] != "C" else " "
                           for c in text).split())[:limit]


def record(row):
    item = {k:clean(row.get(k,""), n) for k,n in
            (("id",300),("title",300),("summary",1800),("source",160),("date",40),("grade",16))}
    if not all(item[k] for k in ("id","title","source")) or item["grade"] not in ("official","reported","unverified"):
        raise ValueError("Invalid result")
    url = row["url"]
    if len(url)>2048 or clean(url,2048)!=url or re.search(r"[\s\\]",url):
        raise ValueError("Invalid citation")
    target = urlsplit(url)
    if target.scheme not in ("https","http") or not target.hostname or target.username is not None:
        raise ValueError("Invalid citation")
    item["url"] = url
    if row.get("partial") is True:
        item["partial"] = True
    return item


def store(readonly=False):
    root = Path.home()/".blume-watch"
    if not readonly:
        root.mkdir(mode=0o700,exist_ok=True)
    def check(path, folder=False):
        st = path.lstat()
        if (getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0)
                or not (stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode) and st.st_nlink==1)
                or os.name=="posix" and (st.st_uid!=os.getuid() or st.st_mode&0o077)):
            raise PermissionError("Private Watch storage required")
    check(root,True)
    path = root/"watch.sqlite3"
    if not readonly:
        try:
            os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
        except FileExistsError:
            pass
    check(path)
    for suffix in ("-journal","-wal","-shm"):
        try:
            check(Path(str(path)+suffix))
        except FileNotFoundError:
            pass
    db = sqlite3.connect(path.as_uri()+("?mode=ro" if readonly else "?mode=rw"),uri=True, timeout=6)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    if not readonly:
        db.execute("PRAGMA secure_delete=ON")
        db.executescript("""
          CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS topics(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, query TEXT NOT NULL,
            minutes INTEGER NOT NULL, active INTEGER DEFAULT 1, shared TEXT DEFAULT '',
            due INTEGER DEFAULT 0, checked INTEGER DEFAULT 0, success INTEGER DEFAULT 0,
            error TEXT DEFAULT '', failures INTEGER DEFAULT 0, found INTEGER DEFAULT 0,
            lease TEXT DEFAULT '', until_time INTEGER DEFAULT 0, UNIQUE(kind,query));
          CREATE TABLE IF NOT EXISTS records(
            num INTEGER PRIMARY KEY AUTOINCREMENT, topic INTEGER REFERENCES topics(id) ON DELETE CASCADE,
            key TEXT, data TEXT, stamp INTEGER, state TEXT, unread INTEGER, UNIQUE(topic,key));
          CREATE INDEX IF NOT EXISTS recent ON records(topic,stamp);
          CREATE TABLE IF NOT EXISTS budget(day TEXT PRIMARY KEY, used INTEGER NOT NULL);
        """)
    return db


def value(db,key):
    row = db.execute("SELECT v FROM settings WHERE k=?",(key,)).fetchone()
    return row[0] if row else ""


def put(db,key,v):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(key,str(v)))


def topics(db, shared=False):
    return db.execute("SELECT * FROM topics "+("WHERE shared=? AND active=1 " if shared else "")+
                      "ORDER BY id",(shared,) if shared else ()).fetchall()


def add(db,kind,query,minutes):
    query = query.strip()
    if not query or len(query)>150 or query!=clean(query,150) or re.search(r"(?i)://|@|[\\<>]",query):
        raise ValueError("Use a short public topic, not a link or email")
    if type(minutes) is not int or not 15<=minutes<=1440:
        raise ValueError("Choose 15 to 1440 minutes")
    adapter(kind,query).validate(kind,query)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if len(topics(db))>=MAX_WATCHES:
            raise ValueError("Watch limit reached")
        return db.execute("INSERT INTO topics(kind,query,minutes) VALUES(?,?,?)",(kind,query,minutes)).lastrowid


def edit(db,idx,action,profile=""):
    if action=="share":
        if profile not in PROFILES or not enabled(db):
            raise ValueError("Start Watch before sharing")
        with db:
            if not db.execute("UPDATE topics SET shared=? WHERE id=? AND active=1",(profile,idx)).rowcount:
                raise ValueError("Unknown or paused watch")
        return
    sql = {
        "pause":"UPDATE topics SET active=0, shared='', lease='', until_time=0 WHERE id=?",
        "resume":"UPDATE topics SET active=1,due=0 WHERE id=?",
        "delete":"DELETE FROM topics WHERE id=?",
        "private":"UPDATE topics SET shared='' WHERE id=?",
    }
    with db:
        if not db.execute(sql[action],(idx,)).rowcount:
            raise ValueError("Unknown or paused watch")


def now():
    return int(time.time())


def freshness(t):
    if not t["active"]:
        return "paused"
    if t["error"]:
        return "stale: "+t["error"]
    if not t["success"]:
        return "awaiting first check"
    if t["due"]+90<now():
        return "overdue"
    return "checked"


def enabled(db, token=None):
    return value(db,"permission")==VERSION and (token is None or token and token==value(db,"worker"))


def stop(db):
    with db:
        put(db,"worker","")
        put(db,"permission","")
        put(db,"contact","")
        db.execute("UPDATE topics SET shared='',lease='',until_time=0")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class WatchError(Exception):
    pass


def public_get(url,headers=None):
    req=Request(url,headers=headers or {})
    with build_opener(NoRedirect()).open(req,timeout=18) as response:
        if response.status!=200 or response.url!=url:
            raise WatchError("source unavailable")
        data=response.read(8388609)
        if len(data)>8388608:
            raise WatchError("response exceeded 8 MiB")
        return data


def clip_time(url, headers):
    # Headers only. Each official public link rotates to a new short clip.
    try:
        req=Request(url,headers=headers,method="HEAD")
        with build_opener(NoRedirect()).open(req,timeout=18) as response:
            if (response.status!=200 or response.url!=url or response.headers.get_content_type()!="video/mp4"
                    or int(response.headers.get("Content-Length","0"))<=0):
                return None
            stamp=parsedate_to_datetime(response.headers["Last-Modified"])
            if stamp.tzinfo:
                return stamp.astimezone(timezone.utc)
    except (TypeError,ValueError,OverflowError,OSError):
        pass
    return None


def reader(db, provider, allowed):
    calls = 0
    def request(url, headers=None, clip=False):
        nonlocal calls
        parts=urlsplit(url)
        if (parts.scheme!="https" or parts.netloc not in provider.HOSTS or parts.fragment
                or len(url)>4096 or "\\" in url):
            raise WatchError("destination blocked")
        if clip:
            if not re.fullmatch(r"https://s3-eu-west-1\.amazonaws\.com/jamcams\.tfl\.gov\.uk/[0-9]{5}\.[0-9]{5}\.mp4",url):
                raise WatchError("destination blocked")
        elif parts.netloc=="s3-eu-west-1.amazonaws.com":
            raise WatchError("destination blocked")
        calls+=1
        if calls>3:
            raise WatchError("request limit reached")
        h={"User-Agent":"BlumeWatch/0.7.1 (https://github.com/randomperson-2343/blume-mcp)"}
        for name, val in (headers or {}).items():
            if name.lower() in ("accept","accept-language"):
                h[name]=val
        if parts.netloc=="tie.digitraffic.fi":
            h.update({"Accept-Encoding":"gzip","Digitraffic-User":"BlumeWatch/"+VERSION})
        if parts.netloc in ("www.sec.gov","data.sec.gov"):
            contact=value(db,"contact")
            if not re.fullmatch(r"[a-zA-Z .'-]{2,60} [a-zA-Z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",contact):
                raise WatchError("SEC contact required")
            h["User-Agent"]="BlumeWatch/0.7.1 "+contact
        if calls>1:
            time.sleep(1)
        day=datetime.now(timezone.utc).date().isoformat()
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not allowed():
                raise WatchError("stopped")
            db.execute("DELETE FROM budget WHERE day<?",(day,))
            db.execute("INSERT OR IGNORE INTO budget VALUES(?,0)",(day,))
            if not db.execute("UPDATE budget SET used=used+1 WHERE day=? AND used<?",(day,DAILY)).rowcount:
                raise WatchError("daily limit reached")
        return clip_time(url,h) if clip else public_get(url,h)
    def get(url, headers=None):
        return request(url,headers)
    get.clip=lambda url:request(url,clip=True)
    return get


def save_items(db,t,rows,stamp):
    if not isinstance(rows,list) or len(rows)>100:
        raise ValueError("Unexpected source result")
    changes=0
    seen=set()
    for result in rows:
        item=record(result)
        key=hashlib.sha256(item["id"].encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        data=json.dumps(item,sort_keys=True,ensure_ascii=False)
        old=db.execute("SELECT data FROM records WHERE topic=? AND key=?",(t["id"],key)).fetchone()
        if old and (old[0]==data or item.get("partial") and not json.loads(old[0]).get("partial")):
            continue
        if old and item["id"].startswith(("tfl:JamCams_","cam:")):
            # A routine clip refresh updates the timestamp, not the alert inbox.
            earlier=json.loads(old[0])
            if item["id"].startswith("cam:sg:"):
                earlier["url"]=item["url"]
            if dict(earlier,date=item["date"])==item:
                db.execute("UPDATE records SET data=?,stamp=? WHERE topic=? AND key=?",(data,stamp,t["id"],key))
                continue
        state="updated" if old else "new" if t["success"] else "baseline"
        unread=int(state!="baseline")
        changes+=unread
        db.execute("""INSERT INTO records(topic,key,data,stamp,state,unread) VALUES(?,?,?,?,?,?)
                  ON CONFLICT(topic,key) DO UPDATE SET data=excluded.data,stamp=excluded.stamp,
                  state=excluded.state,unread=excluded.unread""",(t["id"],key,data,stamp,state,unread))
    db.execute("""DELETE FROM records WHERE topic=? AND num NOT IN
              (SELECT num FROM records WHERE topic=? ORDER BY stamp DESC,num DESC LIMIT ?)""",
              (t["id"],t["id"],MAX_RECORDS))
    db.execute("""UPDATE topics SET success=?,checked=?,error='',failures=0,found=?,due=?,
                  lease='',until_time=0 WHERE id=?""",
               (stamp,stamp,len(seen),stamp+60*t["minutes"],t["id"]))
    return changes


def check(db,idx,worker=None,force=False):
    lease=secrets.token_hex(16)
    with db:
        db.execute("BEGIN IMMEDIATE")
        t=db.execute("SELECT * FROM topics WHERE id=?",(idx,)).fetchone()
        if (not t or not t["active"] or not enabled(db,worker) or t["until_time"]>now()
                or (not force and t["due"]>now())):
            return 0
        db.execute("UPDATE topics SET lease=?,until_time=? WHERE id=?",(lease,now()+150,idx))
    def allowed():
        return enabled(db,worker) and bool(db.execute(
            "SELECT 1 FROM topics WHERE id=? AND active=1 AND lease=?",(idx,lease)).fetchone())
    try:
        provider=adapter(t["kind"],t["query"])
        provider.validate(t["kind"],t["query"])
        source=(provider.provider(t["query"]) or provider) if t["kind"]=="cameras" else provider
        rows=provider.fetch(t["kind"],t["query"],reader(db,source,allowed))
        with db:
            db.execute("BEGIN IMMEDIATE")
            return save_items(db,t,rows,now()) if allowed() else 0
    except WatchError as exc:
        error=str(exc)
    except HTTPError as exc:
        error=f"source returned HTTP {exc.code}"
    except (OSError,TimeoutError):
        error="connection failed"
    except Exception:
        error="unrecognized or incomplete response"
    with db:
        delay=min(86400,60*t["minutes"]*2**min(t["failures"],4))
        db.execute("""UPDATE topics SET checked=?,due=?,failures=failures+1,error=?,
                    lease='',until_time=0 WHERE id=? AND lease=?""",(now(),now()+delay,error,idx,lease))
    return 0


def items(db, topic=0, shared=False, unread=False, limit=20, num=0):
    sql = "SELECT r.* FROM records r JOIN topics t ON r.topic=t.id WHERE 1=1"
    if shared:
        sql+=" AND t.shared=? AND t.active=1"
    if unread:
        sql+=" AND r.unread=1"
    if topic:
        sql+=" AND r.topic=?"
    if num:
        sql+=" AND r.num=?"
    sql+=" ORDER BY r.stamp DESC,r.num DESC LIMIT ?"
    args=([shared] if shared else [])+([topic] if topic else [])+([num] if num else [])+[limit]
    return [dict(record(json.loads(x["data"])),number=x["num"],topic=x["topic"],
                 observed=x["stamp"],change=x["state"]) for x in db.execute(sql,args)]


def compare(db,num,shared=False):
    from watch_history import parallels
    rows=items(db,num=num,shared=shared,limit=1)
    if not rows:
        raise ValueError("Record not available")
    current=rows[0]
    if current["id"].startswith(("tfl:JamCams_","cam:")):
        return {"current":current,"parallels":[]}
    candidates=items(db,shared=shared,limit=1200)
    return {"current":current,"parallels":parallels(current,[r for r in candidates
            if r["number"]!=num and r["url"]!=current["url"] and not r["id"].startswith(("tfl:JamCams_","cam:"))],limit=3)}
