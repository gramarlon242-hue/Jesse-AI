"""Open Windows web links in Chrome, independently of the system default."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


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
    launch_chrome(address)


def open_pdf(path):
    path = Path(path)
    if not path.is_absolute() or path.suffix.casefold() != '.pdf' or not path.is_file():
        raise ValueError('Kies een bestaand lokaal PDF-bestand.')
    launch_chrome(path.as_uri())


def launch_chrome(address):
    executable = chrome_path()
    if executable is None:
        raise ValueError("Google Chrome is niet geïnstalleerd of kan niet worden gevonden.")
    command = [str(executable), "--no-first-run", address]
    flags = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
    streams = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        try:
            subprocess.Popen(command, creationflags=flags, **streams)
        except PermissionError:
            if not flags:
                raise
            # Some Windows jobs forbid breakaway but allow starting Chrome in the current job.
            subprocess.Popen(command, **streams)
    except OSError as exc:
        raise ValueError("Windows kon Google Chrome niet openen.") from exc


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Geef het webadres dat je in Chrome wilt openen.")
    try:
        open_chrome(sys.argv[1])
    except ValueError as exc:
        sys.exit(str(exc))


def search_with_playwright(resources, site, query):
    """Return a verified Google results or YouTube watch URL from a fresh browser session."""
    from .providers import NO_CONSOLE
    query = query.strip()
    if site not in ("google", "youtube") or not 1 <= len(query) <= 500:
        raise ValueError("Kies Google of YouTube en geef een zoekterm.")
    executable = resources.executable("playwright")
    chrome = chrome_path()
    if not chrome or not executable:
        raise ValueError("Installeer Google Chrome en download Playwright bij Modellen.")
    driver = Path(executable).parent
    try:
        proc = subprocess.run([executable, str(Path(__file__).with_name("search_chrome.cjs")), str(driver / "package")],
                              input=json.dumps({"site": site, "query": query, "chrome": str(chrome)}),
                              capture_output=True, text=True, timeout=22, check=True, creationflags=NO_CONSOLE)
        address = json.loads(proc.stdout)
        if not isinstance(address, str):
            raise ValueError("Ongeldig browserresultaat.")
        url = urlsplit(address)
        params = parse_qs(url.query)
        if url.scheme == "https" and url.netloc == "www.google.com" and site == "google" and url.path == "/search" and params.get("q") == [query]:
            from urllib.parse import urlencode
            return "https://www.google.com/search?" + urlencode({"q": query})
        if url.scheme == "https" and url.netloc == "www.youtube.com" and site == "youtube" and url.path == "/watch":
            video = params.get("v", [""])[0]
            if re.fullmatch(r"[a-zA-Z0-9_-]{11}", video):
                return "https://www.youtube.com/watch?v=" + video
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    raise ValueError("Chrome kon het zoekresultaat niet bevestigen. De pagina is mogelijk veranderd of vraagt toestemming.")
