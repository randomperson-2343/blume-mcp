"""Encrypted local snapshot store. Callers enforce an isolated environment before reading."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
import tempfile
from engine import validate, require, canonical, digest

MAGIC=b"BLUME\x01"
LIMIT=96*1024*1024

def _key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    require(isinstance(passphrase,str) and len(passphrase.strip())>=16, "Use at least 16 characters")
    kdf=Scrypt(salt=salt,length=32,n=131072,r=8,p=1)
    return AESGCM(kdf.derive(passphrase.encode("utf-8")))

def pack(snapshots, password):
    require(bool(snapshots),"No case")
    for c in snapshots: validate(c)
    raw=canonical(dict(format=1,versions=snapshots)).encode()
    require(len(raw)<LIMIT-128,"Vault limit reached. Preserve the original.")
    salt=os.urandom(16); nonce=os.urandom(12)
    header=MAGIC+salt+nonce
    return header+_key(password,salt).encrypt(nonce,raw,header)

def unpack(data,password):
    from cryptography.exceptions import InvalidTag
    require(data.startswith(MAGIC) and 50<=len(data)<=LIMIT, "Unrecognized or damaged vault")
    i=len(MAGIC)
    head=data[:i+28]
    try:
        clear=_key(password,data[i:i+16]).decrypt(head[-12:],data[i+28:],head)
    except InvalidTag:
        raise ValueError("Wrong passphrase or damaged vault") from None
    doc=json.loads(clear)
    rows=doc["versions"]
    require(doc["format"]==1 and type(rows) is list and rows,"Invalid vault")
    for n,c in enumerate(rows):
        validate(c)
        if n: _continuation(rows[n-1],c)
    return rows

def _continuation(old,c):
    from engine import GROUPS
    require(all(c[k]==old[k] for k in ("id","privacy","schema","question","title"))
            and c["revision"]==old["revision"]+1 and c["history"][:-1]==old["history"]
            and all(c[k][:len(old[k])]==old[k] for k in GROUPS),"Inconsistent revision chain")

@contextmanager
def mutex(p):
    lock=p.with_suffix(p.suffix+".lock")
    try:
        fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        raise ValueError("Another writer holds the vault lock. Check for an interrupted session.") from None
    try:
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)

def _read(p):
    require(p.is_file() and not p.is_symlink() and p.stat().st_size<=LIMIT,"Expected a local vault file under 96 MiB")
    return p.read_bytes()

def read(path,password):
    data=_read(Path(path))
    return unpack(data,password),digest(data)

def save(path,password,c,expected=None):
    p=Path(path)
    require(p.suffix==".blume" and not p.is_symlink(),"Use a local .blume file")
    validate(c)
    with mutex(p):
        if expected is None:
            require(not p.exists(),"Existing vault. Choose a fresh path.")
            rows=[]
        else:
            old=_read(p)
            require(digest(old)==expected,"File changed. Reopen and reconcile.")
            rows=unpack(old,password)
            _continuation(rows[-1],c)
        rows.append(c)
        data=pack(rows,password)
        fd,name=tempfile.mkstemp(dir=p.parent,prefix=".blume-",suffix=".partial")
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(data);f.flush();os.fsync(f.fileno())
            if expected is None:
                os.link(name,p)
            else:
                require(digest(_read(p))==expected,"File changed before save")
                os.replace(name,p)
            if os.name=="posix":
                d=os.open(p.parent,os.O_RDONLY)
                try: os.fsync(d)
                finally: os.close(d)
        finally:
            Path(name).unlink(missing_ok=True)
    return digest(data)
