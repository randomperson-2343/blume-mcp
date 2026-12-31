"""Local device hygiene checks. Only review() and the schema belong in MCP.

No discovery during import. Never include a command's output, paths, account or
extension identifiers, site patterns, detection names or exceptions in a report.
"""
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import zipfile

_FLAGS = (
    "defender_enabled", "realtime_enabled", "definitions_over_week",
    "clamav_installed", "scan_requested", "scan_finished", "scan_alert",
    "scan_limited", "address_randomization", "apparmor_enabled", "selinux_enforcing",
    "extension_review_limited", "reported_idle_load", "reported_unknown_signins",
    "reported_unexpected_recording",
)
_COUNTS = (
    "active_alerts", "history_entries", "miner_labels", "trojan_labels",
    "spyware_labels", "credential_theft_labels", "profiles_checked",
    "manifests_checked", "broad_site_access", "history_or_tabs",
    "capture_or_debug", "proxy_or_native", "cookies_and_broad_sites",
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "minProperties": 1,
    "properties": {**{k: {"type": "boolean"} for k in _FLAGS},
                   **{k: {"type": "integer", "minimum": 0, "maximum": 9999}
                      for k in _COUNTS}},
}
EXAMPLE = {"manifests_checked": 5, "broad_site_access": 1, "active_alerts": 0}


def review(signals):
    """Pure interpretation of user-supplied flags. No file, network or device IO."""
    if type(signals) is not dict or not signals or len(signals) > len(SCHEMA["properties"]):
        raise ValueError("Supply one or more supported anonymous signals.")
    for key, val in signals.items():
        if type(key) is not str or not ((key in _FLAGS and type(val) is bool) or
                                      (key in _COUNTS and type(val) is int and 0 <= val <= 9999)):
            raise ValueError("Use only supported flags and counts from 0 to 9999.")
    findings, actions = [], []
    get = signals.get
    if get("reported_unexpected_recording") or get("spyware_labels"):
        actions.append("If someone may retaliate, pause before making changes. Use a safer device to make a safety plan and get help. Choose the monitoring plan for guidance.")
    if get("active_alerts") or get("scan_alert"):
        findings.append("antimalware_alert")
        actions.append("Check the security app for the alert and follow its remediation advice. Avoid entering secrets on a suspected device.")
    if get("history_entries") or any(get(k) for k in _COUNTS if k.endswith("_labels")):
        findings.append("detection_history")
        actions.append("Check the date and resolution of past detections. Labels can overlap and past alerts can already be resolved.")
    if get("reported_unknown_signins") or get("credential_theft_labels") or get("reported_unexpected_recording"):
        findings.append("account_or_privacy_review")
        actions.append("From a trusted device, review sign-ins and account recovery settings. Revoke unfamiliar sessions and check microphone and camera access.")
    if get("reported_idle_load") or get("miner_labels"):
        findings.append("resource_use_review")
        actions.append("Check resource use while idle in your system monitor. Updates and normal background tasks can also cause high load.")
    if any(get(k) for k in ("broad_site_access", "cookies_and_broad_sites", "history_or_tabs",
                             "capture_or_debug", "proxy_or_native")):
        findings.append("sensitive_extension_permissions")
        actions.append("Review built-in and third-party software alike. Check who installed each extension and whether it is managed. A broad permission alone does not prove surveillance.")
        actions.append("Review each browser’s extension access. Check which permissions are granted and remove unused extensions you do not trust.")
    if get("extension_review_limited") or get("manifests_checked") == 0:
        findings.append("extension_coverage_limited")
        actions.append("Check extensions manually in profiles that could not be reviewed.")
    if get("defender_enabled") is False or get("realtime_enabled") is False:
        findings.append("check_antivirus_provider")
        actions.append("Check whether a different security provider is active before changing Windows Security settings.")
    if get("definitions_over_week"):
        findings.append("check_definitions")
        actions.append("Check the signature update date with your antivirus provider before relying on its results.")
    if get("address_randomization") is False:
        findings.append("address_randomization_disabled")
        actions.append("Review memory protection settings with your system administrator.")
    if get("scan_limited"):
        findings.append("scan_coverage_limited")
        actions.append("Some items were skipped. Choose a smaller local folder or run a full scan with your security app.")
    if get("scan_requested") and not get("scan_finished"):
        findings.append("scan_unavailable_or_incomplete")
        actions.append("Use a current local antivirus to scan your chosen files. This optional scan requires a supported Linux installation of ClamAV.")
    if not actions:
        actions.append("Keep your operating system, browser and security tools updated. Use your security app for a full scan if you suspect a problem.")
    return {
        "status": "alert" if "antimalware_alert" in findings else "review" if findings else "no_flag_in_supplied_signals",
        "signals": dict(signals), "findings": findings, "next_steps": actions,
        "limits": [
            "Missing signals are unknown. This check cannot rule out spyware, surveillance, credential theft, trojans or hidden mining.",
            "Extension counts describe manifest declarations, including possibly inactive installations. They do not establish use or abuse.",
            "A scan may skip content due to size, permissions or scanner limits. A detection is a lead for investigation."
        ],
    }


def _checked(path, *, trusted=False):
    if not path.is_absolute() or '..' in path.parts or str(path).startswith(('//', '\\\\')):
        raise ValueError
    if os.name == 'nt':
        import ctypes
        # Avoid mapped network drives and offline/cloud placeholders.
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2,3,6):
            raise ValueError
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & (0x400 | 0x1000 | 0x40000 | 0x400000):
            raise ValueError
        if trusted and (info.st_uid != 0 or info.st_mode & 0o022):
            raise ValueError
    return info


def _small_file(path, limit):
    info = _checked(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
        raise ValueError
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) |
                 getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    with os.fdopen(fd, 'rb') as file:
        if not os.path.samestat(info, os.fstat(file.fileno())):
            raise ValueError
        data = file.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def _permissions(data):
    manifest = json.loads(data.decode('utf-8-sig'))
    if not isinstance(manifest, dict) or manifest.get('manifest_version') not in (2, 3):
        raise ValueError
    def strings(items):
        if type(items) is not list or any(type(v) is not str for v in items):
            raise ValueError
        return set(items)
    perms = strings(manifest.get('permissions', []))
    hosts = strings(manifest.get('host_permissions', [])) | perms
    for script in manifest.get('content_scripts', []):
        hosts.update(strings(script['matches']))
    broad = any(h == '<all_urls>' or re.fullmatch(r'(?:https?|\*)://\*/.*', h) for h in hosts)
    return {
        'broad_site_access': broad,
        'history_or_tabs': bool({'history', 'tabs', 'webNavigation'} & perms),
        'capture_or_debug': bool({'tabCapture', 'desktopCapture', 'debugger', 'audioCapture', 'videoCapture'} & perms),
        'proxy_or_native': bool({'proxy', 'nativeMessaging'} & perms),
        'cookies_and_broad_sites': broad and 'cookies' in perms,
    }


_LIMIT = 256 * 1024


def _manifest(path):
    if path.suffix != '.xpi':
        return _permissions(_small_file(path, _LIMIT))
    # Never extract an extension, resolve its locale or execute any of its code.
    with zipfile.ZipFile(io.BytesIO(_small_file(path, 16 * 1024 * 1024))) as archive:
        entries = [i for i in archive.infolist() if i.filename == 'manifest.json']
        if len(entries) != 1:
            raise ValueError
        entry = entries[0]
        if entry.file_size > _LIMIT or entry.flag_bits & 1 or entry.compress_type not in (0, 8):
            raise ValueError
        with archive.open(entry) as stream:
            data = stream.read(_LIMIT + 1)
        if len(data) != entry.file_size:
            raise ValueError
        return _permissions(data)


def _extensions(home, windows):
    config = home / ('AppData/Local' if windows else '.config')
    roots = ([config / p / 'User Data' for p in ('Google/Chrome', 'Microsoft/Edge', 'BraveSoftware/Brave-Browser')]
             if windows else [config / p for p in ('google-chrome', 'microsoft-edge', 'BraveSoftware/Brave-Browser')])
    fox = ([home / 'AppData/Roaming/Mozilla/Firefox/Profiles'] if windows else
           [home / '.mozilla/firefox', home / 'snap/firefox/common/.mozilla/firefox'])
    counts = {k: 0 for k in _COUNTS[_COUNTS.index('profiles_checked'):]}
    counts['extension_review_limited'] = False
    visited = 0

    def entries(folder):
        nonlocal visited
        try:
            if not stat.S_ISDIR(_checked(folder).st_mode):
                raise ValueError
            with os.scandir(folder) as listing:
                for entry in listing:
                    visited += 1
                    if visited > 4096:
                        counts['extension_review_limited'] = True
                        break
                    yield Path(entry.path)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            counts['extension_review_limited'] = True

    remaining_bytes = 96 * 1024 * 1024
    def add(path):
        nonlocal remaining_bytes
        try:
            remaining_bytes -= _checked(path).st_size
            if remaining_bytes < 0:
                raise ValueError
            flags = _manifest(path)
        except Exception:
            counts['extension_review_limited'] = True
            return
        counts['manifests_checked'] += 1
        for k, flag in flags.items():
            counts[k] += int(flag)

    attempts = 0
    for root in roots + fox:
        firefox = root in fox
        for profile in entries(root):
            if not re.fullmatch(r'[A-Za-z0-9]{8}\.[^/\\]+' if firefox else r'Default|Profile [0-9]+', profile.name):
                continue
            folder = profile / ('extensions' if firefox else 'Extensions')
            try:
                if not stat.S_ISDIR(_checked(folder).st_mode):
                    raise ValueError
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                counts['extension_review_limited'] = True
                continue
            counts['profiles_checked'] += 1
            for ext in entries(folder):
                attempts += 1
                if attempts > 256:
                    counts['extension_review_limited'] = True
                    return counts
                if firefox:
                    add(ext if ext.suffix == '.xpi' else ext / 'manifest.json')
                elif re.fullmatch('[a-p]{32}', ext.name):
                    versions = [v for v in entries(ext) if re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,3}(?:_[0-9]+)?', v.name)]
                    if versions:
                        latest = max(versions, key=lambda v: tuple(map(int, re.split('[._]', v.name))))
                        add(latest / 'manifest.json')
                    else:
                        counts['extension_review_limited'] = True
    return counts


# Request only status and label fields from the local Windows security provider.
# Restrict PowerShell module loading to the Windows installation. Only aggregates
# leave the child process. No path, sample, or event log is requested.
_DEFENDER = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$ns='root/Microsoft/Windows/Defender'
$o=@{}
try {
 $s=Get-CimInstance -Namespace $ns -ClassName MSFT_MpComputerStatus -Property AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureAge
 if ($null -ne $s.AntivirusEnabled) { $o.defender_enabled=[bool]$s.AntivirusEnabled }
 if ($null -ne $s.RealTimeProtectionEnabled) { $o.realtime_enabled=[bool]$s.RealTimeProtectionEnabled }
 if ($null -ne $s.AntivirusSignatureAge -and $s.AntivirusSignatureAge -lt 65535) { $o.definitions_over_week=($s.AntivirusSignatureAge -gt 7) }
} catch {}
try {
 $t=@(Get-CimInstance -Namespace $ns -ClassName MSFT_MpThreat -Property IsActive,ThreatName)
 $o.history_entries=$t.Count
 $o.active_alerts=@($t | Where-Object { $_.IsActive -eq $true }).Count
 $o.miner_labels=@($t | Where-Object { $_.ThreatName -match 'CoinMiner|CryptoMiner|CoinMine' }).Count
 $o.trojan_labels=@($t | Where-Object { $_.ThreatName -match 'Trojan|Backdoor' }).Count
 $o.spyware_labels=@($t | Where-Object { $_.ThreatName -match 'Spyware|Keylogger|MonitoringTool' }).Count
 $o.credential_theft_labels=@($t | Where-Object { $_.ThreatName -match 'Stealer|PasswordSteal|^PWS:' }).Count
} catch {}
$o | ConvertTo-Json -Compress
"""


def _windows(system):
    shell = system / 'WindowsPowerShell/v1.0/powershell.exe'
    if not stat.S_ISREG(_checked(shell).st_mode):
        return {}
    env = {'SystemRoot': str(system.parent), 'WINDIR': str(system.parent), 'PATH': str(system),
           'PSModulePath': str(shell.parent / 'Modules'), 'PSModuleAnalysisCachePath': 'NUL',
           'POWERSHELL_TELEMETRY_OPTOUT': '1', 'POWERSHELL_UPDATECHECK': 'Off'}
    r = subprocess.run([str(shell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _DEFENDER],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       timeout=18, cwd=system, env=env, shell=False, check=True)
    obj = json.loads(r.stdout)
    allowed = {'defender_enabled', 'realtime_enabled', 'definitions_over_week', *_COUNTS[:6]}
    if type(obj) is not dict or not obj or not set(obj) <= allowed:
        return {}
    return review(obj)['signals']


_CLAM = Path('/usr/bin/clamscan')


def _linux():
    result = {}
    controls = [('address_randomization', '/proc/sys/kernel/randomize_va_space', {'0':False, '1':True, '2':True}),
                ('apparmor_enabled', '/sys/module/apparmor/parameters/enabled', {'N':False, 'Y':True}),
                ('selinux_enforcing', '/sys/fs/selinux/enforce', {'0':False, '1':True})]
    for key, path, known in controls:
        try:
            data = _small_file(Path(path), 4096).decode('ascii').strip()
            if data in known:
                result[key] = known[data]
        except (OSError, ValueError):
            pass
    try:
        s = _checked(_CLAM, trusted=True)
        result['clamav_installed'] = stat.S_ISREG(s.st_mode) and bool(s.st_mode & 0o111)
    except FileNotFoundError:
        result['clamav_installed'] = False
    except (ValueError, OSError):
        pass
    ages = []
    for suffix in ('cvd','cld'):
        try:
            db = _checked(Path('/var/lib/clamav/daily.' + suffix))
            if stat.S_ISREG(db.st_mode) and db.st_size and db.st_mtime <= time.time():
                ages.append(time.time() - db.st_mtime)
        except (OSError, ValueError):
            pass
    if ages:
        result['definitions_over_week'] = min(ages) > 7 * 86400
    return result


def _scan_list(root):
    """Bound traversal as well as scanner time. Reject links and other filesystems."""
    info = _checked(root)
    todo = [(root, 0)]
    files = []
    limited = False
    visited = size = 0
    while todo:
        path, depth = todo.pop()
        visited += 1
        if visited > 1024 or len(files) >= 128:
            limited = True
            break
        try:
            s = _checked(path)
            if s.st_dev != info.st_dev or not str(path).isprintable() or len(os.fsencode(path)) > 900:
                raise ValueError
            if stat.S_ISDIR(s.st_mode) and depth < 10:
                with os.scandir(path) as listing:
                    for child in listing:
                        if len(todo) + visited >= 1024:
                            limited = True
                            break
                        todo.append((Path(child.path), depth+1))
            elif (stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and 0 < s.st_size <= 64 * 1024**2
                  and size+s.st_size <= 256 * 1024**2):
                files.append(os.fsencode(path)+b'\n')
                size += s.st_size
            else:
                limited = True
        except (ValueError, OSError):
            limited = True
    return b''.join(files), limited


def _scan(path):
    # Only the explicit local invocation supplies a target. The user's path goes
    # through a private pipe, never the command line, shell, or returned output.
    try:
        path = Path(path)
        if len(path.parts) < 3 or path.parts[1] in ('sys','proc','dev','run') or not str(path).isprintable():
            raise ValueError
        _checked(path)
        binary = _checked(_CLAM, trusted=True)
        if not stat.S_ISREG(binary.st_mode) or not binary.st_mode & 0o111:
            raise ValueError
        files,limited = _scan_list(path)
        if not files:
            return {'scan_finished':False, 'scan_limited':True}
        result = subprocess.run(
            [str(_CLAM), '--file-list=/dev/stdin', '--cross-fs=no',
             '--follow-dir-symlinks=0', '--follow-file-symlinks=0', '--official-db-only=yes',
             '--max-filesize=64M', '--max-scansize=128M', '--max-dir-recursion=12', '--quiet'],
            input=files, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=120, shell=False, cwd='/', env={'PATH':'/usr/bin:/bin','LANG':'C'})
        if result.returncode in (0, 1):
            return {'scan_finished':True, 'scan_alert':result.returncode == 1, 'scan_limited':limited}
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return {'scan_finished':False}


def run_local(scan_path=None):
    """Local CLI only. Never register this function as a tool or run on import."""
    if (not sys.stdin.isatty() or any(os.environ.get(k) for k in
            ('SSH_CLIENT','SSH_CONNECTION','SSH_TTY','CODESPACES','CODEX_CLOUD','GITHUB_ACTIONS',
             'REMOTE_CONTAINERS','CLOUD_SHELL','COLAB_RELEASE_TAG','WSL_INTEROP'))):
        raise PermissionError('Use an interactive local terminal.')
    windows = sys.platform == 'win32'
    if windows:
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin():
            raise PermissionError('Use a non-administrator terminal.')
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetSystemDirectoryW(buf,len(buf))
        if not 0 < size < len(buf):
            raise OSError('Windows system directory unavailable.')
        try:
            signals = _windows(Path(buf.value))
        except (OSError, ValueError, subprocess.SubprocessError):
            signals = {}
    elif sys.platform == 'linux':
        if os.geteuid()==0 or os.getuid()!=os.geteuid():
            raise PermissionError('Run as a regular user without sudo.')
        signals = _linux()
    else:
        raise OSError('Local device checks support Windows and Linux.')
    signals.update(_extensions(Path.home(), windows))
    if scan_path is not None:
        signals['scan_requested'] = True
        if not windows and signals.get('clamav_installed'):
            signals.update(_scan(scan_path))
        else:
            signals['scan_finished'] = False
    report = review(signals)
    report['platform'] = 'windows' if windows else 'linux'
    if windows and 'defender_enabled' not in signals:
        report['limits'].append('Defender status was unavailable. Check the active provider in Windows Security.')
    if windows:
        report['next_steps'].append("For an independent scan when safe, open Windows Security, then Virus & threat protection and Scan options. Review Protection history. Save work first if choosing a scan that restarts Windows.")
    if windows and 'history_entries' not in signals:
        report['limits'].append('Defender history was unavailable. Check Windows Security directly.')
    if not windows:
        report['limits'].append('Linux checks include available settings and standard ClamAV paths. Package presence does not show active protection.')
        if 'definitions_over_week' in signals:
            report['limits'].append('ClamAV update age is estimated from local daily signature file timestamps.')
        if scan_path is not None:
            report['limits'].append('The optional local scan covers up to 128 regular files, 64 MiB per file and 256 MiB total, within ten directory levels.')
    return report
