"""Apps and games installed on this Windows pc, so "open spotify" starts the app instead of a website.

Sources:
- Start menu (Get-StartApps, or the AppsFolder shell namespace): ordinary and Microsoft Store apps.
- Epic Games Launcher manifests: games such as Fortnite, started through the launcher.
- Steam library manifests: Steam games, started through Steam.
Everything is read locally and cached for a few minutes. On other systems the index is empty.
"""
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

CACHE_SECONDS = 600
JUNK = re.compile(r"\b(?:uninstall|verwijder|verwijderen|de-?install|help|readme|lees mij|manual|handleiding|"
                  r"documentation|documentatie|release notes|website|support|licen[cs]e|redistributable|"
                  r"crash ?report|updater|setup|installer)\b", re.I)
# What people say -> how the entry is usually called.
ALIASES = {
    "epic": "epicgameslauncher", "epicgames": "epicgameslauncher", "epiclauncher": "epicgameslauncher",
    "minecraft": "minecraftlauncher", "roblox": "robloxplayer", "cs2": "counterstrike2",
    "counterstrike": "counterstrike2", "csgo": "counterstrike2", "gta5": "grandtheftautov", "gtav": "grandtheftautov",
    "gta": "grandtheftautov", "lol": "leagueoflegends", "league": "leagueoflegends", "valo": "valorant",
    "teams": "microsoftteams", "edge": "microsoftedge", "vscode": "visualstudiocode", "code": "visualstudiocode",
    "word": "word", "excel": "excel", "powerpoint": "powerpoint", "outlook": "outlook",
    "rekenmachine": "calculator", "kladblok": "notepad", "verkenner": "fileexplorer",
}
# Games that start through a launcher; used when the game itself is not installed yet.
LAUNCHED_BY = {"fortnite": "epicgameslauncher", "rocketleague": "epicgameslauncher", "fallguys": "epicgameslauncher",
               "counterstrike2": "steam", "dota2": "steam", "apexlegends": "steam", "rust": "steam"}


@dataclass(frozen=True)
class Entry:
    name: str
    kind: str      # "app" or "game"
    via: str       # "start", "epic" or "steam"
    target: str    # what Windows starts: an AppsFolder id or a launcher address

    @property
    def launch(self):
        return ("shell:AppsFolder\\" + self.target) if self.via == "start" else self.target


def key(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[™®©]", "", text)
    return re.sub(r"[^\w]", "", text).replace("_", "")


START_APPS = r'''
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$apps = @()
if (Get-Command Get-StartApps -ErrorAction SilentlyContinue) {
    $apps = @(Get-StartApps | ForEach-Object { @{ name = $_.Name; id = $_.AppID } })
}
if ($apps.Count -eq 0) {
    $folder = (New-Object -ComObject Shell.Application).NameSpace('shell:::{4234d49b-0245-4df3-b780-3893943456e1}')
    if ($folder) { $apps = @($folder.Items() | ForEach-Object { @{ name = $_.Name; id = $_.Path } }) }
}
ConvertTo-Json -InputObject @($apps) -Compress -Depth 3
'''


def start_apps(run=subprocess.run):
    if os.name != "nt":
        return []
    from .providers import NO_CONSOLE
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    try:
        output = run([str(root / "System32/WindowsPowerShell/v1.0/powershell.exe"), "-NoLogo", "-NoProfile",
                      "-NonInteractive", "-Command", START_APPS], capture_output=True, timeout=25, check=True,
                     creationflags=NO_CONSOLE).stdout
        rows = json.loads(output.decode("utf-8-sig") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    rows = rows if isinstance(rows, list) else [rows]
    return [Entry(row["name"], "app", "start", row["id"]) for row in rows
            if isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("id"), str)
            and row["name"].strip() and row["id"].strip() and not JUNK.search(row["name"])]


def epic_games(data=None):
    folder = Path(data or os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    found = []
    try:
        manifests = sorted(folder.glob("*.item"))
    except OSError:
        return []
    for path in manifests:
        try:
            item = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        name, app = item.get("DisplayName"), item.get("AppName")
        namespace, catalog = item.get("CatalogNamespace"), item.get("CatalogItemId")
        if (not all(isinstance(value, str) and value for value in (name, app, namespace, catalog))
                or item.get("bIsIncompleteInstall") or item.get("bIsApplication") is False):
            continue
        address = ("com.epicgames.launcher://apps/" + quote(f"{namespace}:{catalog}:{app}", safe="")
                   + "?action=launch&silent=true")
        found.append(Entry(name, "game", "epic", address))
    return found


def steam_root():
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as handle:
            return Path(winreg.QueryValueEx(handle, "SteamPath")[0])
    except OSError:
        return None


def steam_games(root=None):
    root = root or steam_root()
    if not root:
        return []
    libraries = [Path(root)]
    try:
        listing = (Path(root) / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore")
        libraries += [Path(path.replace("\\\\", "\\")) for path in re.findall(r'"path"\s+"([^"]+)"', listing)]
    except OSError:
        pass
    found, seen = [], set()
    for library in libraries:
        try:
            manifests = sorted((library / "steamapps").glob("appmanifest_*.acf"))
        except OSError:
            continue
        for path in manifests:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            ident, name = re.search(r'"appid"\s+"(\d+)"', text), re.search(r'"name"\s+"([^"]+)"', text)
            if not ident or not name or ident[1] in seen or re.search(
                    r"redistributable|proton|steam linux runtime|steamworks", name[1], re.I):
                continue
            seen.add(ident[1])
            found.append(Entry(name[1], "game", "steam", f"steam://rungameid/{ident[1]}"))
    return found


_cache = {"time": None, "entries": []}
_lock = threading.Lock()


def index(refresh=False):
    with _lock:
        if refresh or _cache['time'] is None or time.monotonic() - _cache["time"] > CACHE_SECONDS:
            entries = [*epic_games(), *steam_games(), *start_apps()] if os.name == "nt" else []
            _cache.update(time=time.monotonic(), entries=entries)
        return list(_cache["entries"])


def warmup():
    """Read the installed-app catalog while the desktop starts, before the first request."""
    if os.name == 'nt':
        threading.Thread(target=index, name='jesse-apps', daemon=True).start()


def score(wanted, entry):
    have = key(entry.name)
    alias = ALIASES.get(wanted)
    if wanted == have:
        return 100
    if alias and alias == have:
        return 95
    if len(wanted) >= 4 and have.startswith(wanted):
        return 80 - min(20, len(have) - len(wanted))
    if alias and len(alias) >= 4 and have.startswith(alias):
        return 75 - min(20, len(have) - len(alias))
    if len(have) >= 4 and wanted.startswith(have) and len(wanted) - len(have) <= 6:
        return 60
    return 0


def find(name, entries=None, minimum=60):
    """The installed app or game the user most likely means, or None."""
    wanted = key(name)
    if len(wanted) < 2:
        return None
    best, best_score = None, 0
    for entry in entries if entries is not None else index():
        points = score(wanted, entry)
        if points > best_score or (points == best_score and best and entry.kind == "game" and best.kind != "game"):
            best, best_score = entry, points
    return best if best_score >= minimum else None


def launcher_for(name, entries=None):
    """A launcher to open when a known game is not installed yet (Fortnite -> Epic Games Launcher)."""
    wanted = ALIASES.get(key(name), key(name))
    launcher = LAUNCHED_BY.get(wanted)
    return find(launcher, entries, minimum=95) if launcher else None


def launch(entry):
    """Start the app or game; launcher addresses (Epic, Steam) start their launcher first."""
    if entry.via == "start":
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        flags = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
        try:
            subprocess.Popen([str(root / "explorer.exe"), entry.launch], creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except PermissionError:
            os.startfile(entry.launch)
    else:
        os.startfile(entry.launch)
