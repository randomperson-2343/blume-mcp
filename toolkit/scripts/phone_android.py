"""Owner-authorized USB Android checks for the interactive local menu only.

The caller confirms ownership and asks for an existing trusted SDK binary.
Never dispatch this module from MCP. No discovery or subprocesses on import.
"""
from datetime import date
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading

import device_review


_REMOTE = ("SSH_CLIENT", "SSH_CONNECTION", "SSH_TTY", "CODESPACES", "CODEX_CLOUD",
           "GITHUB_ACTIONS", "REMOTE_CONTAINERS", "CLOUD_SHELL", "COLAB_RELEASE_TAG",
           "WSL_INTEROP", "WSL_DISTRO_NAME", "SUDO_UID", "CI")
_LIMIT = 32 * 1024
_TIMEOUT = 10

# One fixed command keeps all five reads on the same USB transport. The guard
# requires Android's ordinary shell UID. No caller data enters the command.
_READ = " && ".join((
    'test "$(/system/bin/id -u)" = 2000',
    "/system/bin/settings --user current get secure enabled_accessibility_services",
    "/system/bin/settings --user current get secure enabled_notification_listeners",
    "/system/bin/settings --user current get secure always_on_vpn_app",
    "/system/bin/getprop ro.boot.verifiedbootstate",
    "/system/bin/getprop ro.build.version.security_patch",
))


def _environment():
    if (not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))
            or any(os.environ.get(k) for k in _REMOTE)):
        raise ValueError
    # No inherited ADB_SERVER_SOCKET, ANDROID_SERIAL, trace settings, proxy,
    # vendor key paths, user search paths or dynamic loader overrides.
    env = {"ADB_MDNS": "0", "ADB_MDNS_AUTO_CONNECT": "0", "ADB_EMU": "0",
           "ADB_LOCAL_TRANSPORT_MAX_PORT": "0"}
    if sys.platform == "win32":
        import ctypes
        if (ctypes.windll.shell32.IsUserAnAdmin()
                or ctypes.windll.user32.GetSystemMetrics(0x1000)):  # remote desktop
            raise ValueError
        buf = ctypes.create_unicode_buffer(32768)
        if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf)) < len(buf):
            raise ValueError
        env.update(SystemRoot=str(Path(buf.value).parent), PATH=buf.value)
    elif (sys.platform in ("linux", "darwin") and os.geteuid() != 0
          and os.geteuid() == os.getuid() and os.getegid() == os.getgid()):
        env.update(PATH="/usr/bin:/bin", LC_ALL="C")
    else:
        raise ValueError
    return env


def _check_binary(adb):
    windows = sys.platform == "win32"
    if (not isinstance(adb, Path) or not adb.is_absolute()
            or adb.parent.name != "platform-tools" or not str(adb).isprintable()
            or adb.name != ("adb.exe" if windows else "adb")
            or windows and ":" in str(adb)[2:]):
        raise ValueError
    info = device_review._checked(adb)  # reject links, Windows network paths and placeholders
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.access(adb, os.X_OK)
            or info.st_mode & (stat.S_ISUID | stat.S_ISGID)):
        raise ValueError
    if not windows:
        for entry in (adb, *adb.parents):
            meta = entry.lstat()
            if meta.st_uid not in (0, os.getuid()) or meta.st_mode & 0o022:
                raise ValueError
    # Reject scripts or wrappers. File format alone cannot authenticate a
    # binary, so the user must select a trusted Platform Tools installation.
    with adb.open("rb") as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            raise ValueError
        magic = f.read(4)
    if windows:
        valid = magic.startswith(b"MZ")
    elif sys.platform == "darwin":
        valid = magic in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")
    else:
        valid = magic == b"\x7fELF"
    if not valid:
        raise ValueError


def _read(adb, env):
    # Numeric loopback targets the existing local ADB server. -d refuses
    # wireless targets and ambiguous USB connections. No PTY or stdin.
    cmd = [str(adb), "-H", "127.0.0.1", "-P", "5037", "-d", "shell", "-n", "-T", _READ]
    with subprocess.Popen(cmd, env=env, cwd=str(adb.parent), shell=False, close_fds=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as proc:
        # Bound both memory and elapsed time even when the phone never closes
        # its output or continues writing. Nothing is spooled to disk.
        deadline = threading.Timer(_TIMEOUT, proc.kill)
        try:
            deadline.start()
            data = proc.stdout.read(_LIMIT + 1)
            if len(data) > _LIMIT or proc.wait(timeout=_TIMEOUT) != 0:
                raise ValueError
            return data
        finally:
            deadline.cancel()
            if proc.poll() is None:
                proc.kill()


_PACKAGE = rb"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+"
_COMPONENT = re.compile(_PACKAGE + rb"/\.?[A-Za-z_$][A-Za-z0-9_$.]*")


def _count(line):
    if line in (b"", b"null"):
        return 0
    parts = line.split(b":")
    if len(parts) > 256 or any(not _COMPONENT.fullmatch(p) for p in parts):
        raise ValueError
    return len(set(parts))


def _parse(data):
    # Retain only counts of configured entries. Notification listeners use
    # a legacy setting and may not describe all access on newer builds.
    data = data.replace(b"\r\n", b"\n")
    if not data.endswith(b"\n") or data.count(b"\n") != 5:
        raise ValueError
    access, listeners, vpn, boot, patch = data[:-1].split(b"\n")
    result = {"accessibility_services": _count(access),
              "notification_listeners": _count(listeners)}
    if vpn not in (b"", b"null") and not re.fullmatch(_PACKAGE, vpn):
        raise ValueError
    result["always_on_vpn"] = int(vpn not in (b"", b"null"))
    if boot:
        if boot not in (b"green", b"yellow", b"orange"):
            raise ValueError
        result["verified_boot_green"] = int(boot == b"green")
    if patch:
        if not re.fullmatch(rb"[0-9]{4}-[0-9]{2}-[0-9]{2}", patch):
            raise ValueError
        days = (date.today() - date.fromisoformat(patch.decode("ascii"))).days
        if 0 <= days <= 9999:
            result["patch_age_days"] = days
    return result


def scan(adb: Path) -> dict[str, int]:
    """Return anonymous counts or one generic failure, never device output."""
    try:
        env = _environment()
        _check_binary(adb)
        return _parse(_read(adb, env))
    except Exception:
        # Drop the exception context too. Errors can contain local paths,
        # adb diagnostics, device IDs or arbitrary bytes supplied by a device.
        pass
    raise ValueError("USB review unavailable. Use a trusted local terminal, the official platform tools and one already authorized USB phone.")
