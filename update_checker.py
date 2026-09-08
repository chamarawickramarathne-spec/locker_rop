import os
import sys
import json
import ctypes
import shutil
import tempfile
import urllib.request

APP_VERSION = "1.0.3"
GITHUB_REPO = "chamarawickramarathne-spec/locker_rop"
RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
USER_AGENT = "LockerPro-Updater"


def _version_parts(version):
    """Turn 'v1.2.3-beta' into a comparable [1, 2, 3] list."""
    parts = []
    for chunk in str(version).lstrip("vV").split("."):
        num = ""
        for ch in chunk:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    return parts


def is_newer(current, latest):
    """True if latest tag is a higher version than current."""
    return _version_parts(latest) > _version_parts(current)


def check_for_update(timeout=8):
    """Return {version, url, notes} if a newer release exists, else None."""
    req = urllib.request.Request(
        RELEASE_API,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    tag = data.get("tag_name", "")
    version = tag.lstrip("vV")
    if not version or not is_newer(APP_VERSION, version):
        return None

    url = None
    for asset in data.get("assets", []):
        if asset.get("name", "").lower().endswith(".exe"):
            url = asset.get("browser_download_url")
            break
    if not url:
        return None

    return {
        "version": version,
        "url": url,
        "notes": data.get("body", "") or "See GitHub release notes.",
    }


def download_update(url, dest, progress_cb=None):
    """Stream url into dest, calling progress_cb(fraction) while downloading."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:
        total = int(resp.headers.get("Content-Length", 0)) or 0
        done = 0
        with open(dest, "wb") as out:
            while True:
                block = resp.read(65536)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if progress_cb and total:
                    progress_cb(done / total)
    return dest


def apply_update(new_exe):
    """Swap the running exe for new_exe via an elevated batch updater."""
    if not getattr(sys, "frozen", False):
        return False

    current = sys.executable
    app_dir = os.path.dirname(current)
    staged = os.path.join(app_dir, "Locker Pro_update.exe")
    try:
        shutil.copy2(new_exe, staged)
    except Exception:
        return False

    exe_name = os.path.basename(current)
    bat_path = os.path.join(tempfile.gettempdir(), "locker_pro_updater.bat")
    bat = (
        "@echo off\r\n"
        "title Locker Pro Updater\r\n"
        f'taskkill /f /im "{exe_name}" >nul 2>&1\r\n'
        ":wait\r\n"
        "ping 127.0.0.1 -n 2 >nul\r\n"
        f'tasklist /fi "IMAGENAME eq {exe_name}" 2>nul | find /i "{exe_name}" >nul && goto wait\r\n'
        f'del /f /q "{current}" >nul 2>&1\r\n'
        f'move /y "{staged}" "{current}" >nul 2>&1\r\n'
        f'if not exist "{current}" ( ping 127.0.0.1 -n 3 >nul & move /y "{staged}" "{current}" >nul 2>&1 )\r\n'
        f'start "" "{current}"\r\n'
        'del /f /q "%~f0"\r\n'
    )
    try:
        with open(bat_path, "w", encoding="utf-8") as f:
            f.write(bat)
        ctypes.windll.shell32.ShellExecuteW(None, "runas", bat_path, None, None, 1)
        return True
    except Exception:
        return False
