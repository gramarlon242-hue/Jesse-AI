"""Open Windows web links in Chrome, independently of the system default."""

import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def chrome_path():
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        folder = os.environ.get(variable)
        if folder:
            candidate = Path(folder) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if candidate.is_file():
                return candidate
    if os.name == "nt":
        import winreg
        entry = r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                value = winreg.QueryValue(hive, entry)
                candidate = Path(value.strip('"'))
                if candidate.name.casefold() == "chrome.exe" and candidate.is_file():
                    return candidate
            except OSError:
                continue
    return None


def open_chrome(address):
    url = urlsplit(address)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        raise ValueError("Gebruik een geldig HTTP- of HTTPS-adres voor Chrome.")
    executable = chrome_path()
    if executable is None:
        raise ValueError("Google Chrome is niet geïnstalleerd of kan niet worden gevonden.")
    command = [str(executable), address]
    try:
        subprocess.Popen(command, creationflags=getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise ValueError("Windows kon Google Chrome niet openen.") from exc
