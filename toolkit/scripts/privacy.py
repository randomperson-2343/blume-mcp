"""Fail-closed adapter checks for protected local sessions. These do not attest the host."""
import os
import sys
from pathlib import Path

def _windows():
    # Read the adapter table directly. Never launch a shell to inspect connectivity.
    import ctypes as ct
    from ctypes import wintypes as w
    class Adapter(ct.Structure): pass
    ptr=ct.POINTER(Adapter)
    Adapter._fields_=[("length",w.ULONG),("index",w.DWORD),("next",ptr),
        ("name",ct.c_void_p),("addresses",ct.c_void_p*4),("strings",ct.c_void_p*3),
        ("mac",ct.c_ubyte*8),("mac_length",w.DWORD),("flags",w.DWORD),("mtu",w.DWORD),
        ("iftype",w.DWORD),("state",ct.c_int)]
    enum=ct.WinDLL("iphlpapi").GetAdaptersAddresses
    size=w.ULONG(0)
    if enum(0,0x100,None,None,ct.byref(size))!=111 or size.value>16*1024*1024: return False
    buf=ct.create_string_buffer(size.value)
    if enum(0,0x100,None,buf,ct.byref(size))!=0: return False
    cur=ct.cast(buf,ptr)
    loopback=False
    while cur:
        a=cur.contents
        if a.length<ct.sizeof(Adapter): return False
        if a.iftype==24: loopback=True
        elif a.state not in (2,6,7): return False
        cur=a.next
    return loopback

def _linux():
    net=Path("/sys/class/net")
    if not (net/"lo").exists(): return False
    for nic in net.iterdir():
        if nic.name=="lo": continue
        if (nic/"operstate").read_text().strip() not in ("down","notpresent","lowerlayerdown"): return False
        if int((nic/"flags").read_text().strip(),16)&1: return False
    return True

def isolated():
    if any(os.environ.get(k) for k in ("SSH_CLIENT","SSH_CONNECTION","CODESPACES","CLOUD_SHELL","COLAB_RELEASE_TAG","WSL_INTEROP","GITHUB_ACTIONS","REMOTE_CONTAINERS","CODEX_CLOUD")):
        return False
    try:
        if sys.platform=="linux": return _linux()
        if sys.platform=="win32": return _windows()
    except Exception:
        return False
    return False

def guard():
    if not isolated():
        raise PermissionError("Isolation unconfirmed. Disconnect or disable all network adapters on a dedicated local system. Access blocked.")
    return True
