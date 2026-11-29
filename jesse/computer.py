"""Explicit desktop commands available to the local Windows application."""

import ctypes
import os
import re
import struct
import subprocess
import threading
import zlib
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .apps import ALIASES, APPS
from .chrome import open_chrome


PROGRAMS = {
    "kladblok": ("Kladblok", "notepad.exe"),
    "notepad": ("Kladblok", "notepad.exe"),
    "rekenmachine": ("Rekenmachine", "calc.exe"),
    "calculator": ("Rekenmachine", "calc.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "verkenner": ("Verkenner", "explorer.exe"),
    "explorer": ("Verkenner", "explorer.exe"),
}
FOLDERS = {
    "bureaublad": ("Bureaublad", "shell:Desktop"),
    "desktop": ("Bureaublad", "shell:Desktop"),
    "documenten": ("Documenten", "shell:Personal"),
    "downloads": ("Downloads", "shell:Downloads"),
}
WEBSITES = {"roblox": ("Roblox", "https://www.roblox.com/")}
ROBLOX_GAMES = {"steal a creature": ("Steal a Creature", "107203649927250")}
ROBLOX_SEARCH_TITLES = {"create a creature": "Create a Creature"}
AUTOMATION_LOCK = threading.Lock()


def browser_reference(prompt):
    match = re.fullmatch(
        r"(open|zoek)\s+(?:het|die|dat|deze)(?:\s+(?:site|website|pagina|spel))?"
        r"\s+(?:op|in)\s+(?:google(?:\s+chrome)?|chrome)[.!?]?", prompt.strip(), re.I,
    )
    return match[1].lower() if match else None


def browser_destination(action):
    if action:
        kind, label, value = action
        if kind in ("website", "roblox_search"):
            return label, value
        if kind == "roblox_game":
            return label, f"https://www.roblox.com/games/{value}"
    return None


def google_search(label):
    return "website", label, "https://www.google.com/search?" + urlencode({"q": label})


def roblox_command(text):
    compound = re.fullmatch(
        r"(?:(?:graag|please) )?(?:ga naar|open|surf naar|go to)\s+roblox\s*,?\s+en\s+"
        r"(?:speel|start|open)\s+(.{1,120})", text, re.I,
    )
    standalone = re.fullmatch(r"(?:speel|start|open)\s+(.{1,120}?)\s+(?:op|in)\s+roblox[.!?]?", text, re.I)
    known_only = re.fullmatch(r"(?:speel|start|open)\s+(.{1,120})", text, re.I)
    match = compound or standalone or known_only
    if not match:
        return None
    title = " ".join(match[1].strip(" \t.!?\"'“”‘’").split())
    if game := ROBLOX_GAMES.get(title.casefold()):
        return "roblox_game", *game
    search_title = ROBLOX_SEARCH_TITLES.get(title.casefold())
    if title and (compound or standalone or search_title):
        title = search_title or title
        query = urlencode({"Keyword": title})
        return "roblox_search", title, f"https://www.roblox.com/discover/?{query}"
    return None


def parse_command(prompt):
    text = prompt.strip()
    if re.fullmatch(r"(?:(?:heb|krijg) je toegang tot (?:mijn |deze )?(?:lokale )?computer"
                    r"|(?:kan|kun) je (?:mijn |deze )?(?:lokale )?(?:computer|pc) bedienen)[.!?]?", text, re.I):
        return "help", "Computer", None
    if re.fullmatch(
        r"(?:maak(?: mij)? (?:een )?(?:screenshot|schermafbeelding|schermopname)"
        r"|take (?:a )?screenshot)(?: van (?:mijn|het) scherm)?[.!?]?",
        text, re.I,
    ):
        return "capture", "Hoofdscherm", None
    if game := roblox_command(text):
        return game
    target_text = re.fullmatch(r"(?:(?:graag|please) )?(?:open|ga naar|surf naar|go to)\s+(.+)", text, re.I)
    if not target_text:
        target_text = re.fullmatch(r"(?:(?:kun|kan|wil) je|zou je)\s+(.+?)\s+openen[.!?]?", text, re.I)
    if not target_text:
        return None
    target = target_text[1].strip()
    name = re.sub(r"^(?:mijn|de map|de) ", "", target.lower().rstrip(".!?"))
    if name in PROGRAMS:
        return "program", *PROGRAMS[name]
    if name in FOLDERS:
        return "folder", *FOLDERS[name]
    if name in WEBSITES:
        return "website", *WEBSITES[name]
    if name in ALIASES:
        key = ALIASES[name]
        return "app", APPS[key].name, key
    if re.fullmatch(r"https?://[^\s<>\x00-\x1f\x7f\"\\]{1,2048}", target, re.I):
        try:
            url = urlsplit(target)
            if url.hostname and not url.username and url.password is None:
                return "website", url.hostname, target
        except ValueError:
            pass
    if not re.search(r"[:/\\]", target):
        return "unknown_target", target, None
    return None


def perform(action, target):
    kind, label, value = action
    if kind == "help":
        return ("Ik kan op deze Windows-pc ondersteunde programma’s, mappen en websites openen en je "
                "hoofdscherm vastleggen. Probeer ‘Ga naar Roblox’, ‘Open Kladblok’ of ‘Maak een screenshot’.", None)
    if kind == "capture":
        capture_primary_screen(target)
        return "Ik heb een screenshot van je hoofdscherm gemaakt.", target.name
    if kind == "unknown_target":
        return f"Ik herken ‘{label}’ nog niet. Geef het webadres of zeg op welk platform het staat.", None
    try:
        if kind == "roblox_game":
            try:
                os.startfile(f"roblox://placeId={value}")
            except OSError:
                open_chrome(f"https://www.roblox.com/games/{value}")
                return f"Ik heb de Roblox-pagina van {label} geopend. Klik daar op Spelen.", None
            return f"Ik heb Roblox gevraagd om {label} te starten.", None
        if kind == "roblox_search":
            open_chrome(value)
            return f"Ik heb op Roblox gezocht naar ‘{label}’ en de resultaten in Chrome geopend.", None
        if kind == "website":
            open_chrome(value)
            return f"Ik heb {label} geopend in Google Chrome.", None
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        if kind == "program":
            app = root / ("explorer.exe" if value == "explorer.exe" else "System32/" + value)
            command = [str(app)]
        else:
            command = [str(root / "explorer.exe"), value]
        try:
            subprocess.Popen(command, creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except PermissionError:
            os.startfile(command[0] if kind == "program" else value)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    except OSError as exc:
        raise RuntimeError(f"Windows kon {label} niet openen.") from exc
    return f"Windows heeft {label} geopend.", None


class BitmapInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
        ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
        ("image_size", wintypes.DWORD), ("x_pixels", wintypes.LONG), ("y_pixels", wintypes.LONG),
        ("colors", wintypes.DWORD), ("important", wintypes.DWORD),
    ]


def capture_primary_screen(target):
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    pointer = ctypes.c_void_p
    integer = ctypes.c_int
    user.GetDC.argtypes, user.GetDC.restype = [pointer], pointer
    user.ReleaseDC.argtypes = [pointer, pointer]
    gdi.CreateCompatibleDC.argtypes, gdi.CreateCompatibleDC.restype = [pointer], pointer
    gdi.CreateDIBSection.argtypes = [pointer, ctypes.POINTER(BitmapInfo), integer,
                                     ctypes.POINTER(pointer), pointer, wintypes.DWORD]
    gdi.CreateDIBSection.restype = pointer
    gdi.SelectObject.argtypes, gdi.SelectObject.restype = [pointer, pointer], pointer
    gdi.DeleteObject.argtypes = [pointer]
    gdi.DeleteDC.argtypes = [pointer]
    gdi.SetStretchBltMode.argtypes = [pointer, integer]
    gdi.StretchBlt.argtypes = [pointer, *([integer] * 4), pointer, *([integer] * 4), wintypes.DWORD]

    width, height = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    if width <= 0 or height <= 0:
        raise RuntimeError("Windows heeft geen actief hoofdscherm.")
    scale = min(1, 1920 / max(width, height))
    w, h = max(1, int(width * scale)), max(1, int(height * scale))
    screen = user.GetDC(None)
    if not screen:
        raise RuntimeError("Windows geeft Jesse geen toegang tot dit scherm.")
    memory = bitmap = old = None
    try:
        memory = gdi.CreateCompatibleDC(screen)
        pixels = pointer()
        info = BitmapInfo(ctypes.sizeof(BitmapInfo), w, -h, 1, 32)
        bitmap = gdi.CreateDIBSection(screen, ctypes.byref(info), 0, ctypes.byref(pixels), None, 0)
        if not memory or not bitmap or not pixels:
            raise RuntimeError("Windows kon geen schermopname voorbereiden.")
        old = gdi.SelectObject(memory, bitmap)
        gdi.SetStretchBltMode(memory, 4)
        if not old or not gdi.StretchBlt(memory, 0, 0, w, h, screen, 0, 0, width, height, 0x40CC0020):
            raise RuntimeError("Windows kon het scherm niet vastleggen.")
        bgra = ctypes.string_at(pixels, w * h * 4)
    finally:
        if old:
            gdi.SelectObject(memory, old)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if memory:
            gdi.DeleteDC(memory)
        user.ReleaseDC(None, screen)
    target.write_bytes(encode_png(w, h, bgra))


def encode_png(width, height, bgra):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    stride = width * 3 + 1
    scan = bytearray(stride * height)
    for y in range(height):
        row = bgra[y * width * 4:(y + 1) * width * 4]
        start = y * stride + 1
        stop = (y + 1) * stride
        scan[start:stop:3] = row[2::4]
        scan[start + 1:stop:3] = row[1::4]
        scan[start + 2:stop:3] = row[0::4]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(scan, 3)) + chunk(b"IEND", b"")


def automate(action):
    import json
    from .providers import NO_CONSOLE

    action_type = action.get("action")
    if action_type not in ("windows", "inspect", "click", "write"):
        raise ValueError("Onbekende Windows-actie.")
    if action_type != "windows" and (type(action.get("window")) is not int or action["window"] <= 0):
        raise ValueError("Selecteer eerst een Windows-venster.")
    if action_type in ("click", "write"):
        if any(type(action.get(option, False)) is not bool for option in ("cursor", "highlight")):
            raise ValueError("Ongeldige instelling voor de aanwijzer.")
        if not re.fullmatch(r"-?\d+(,-?\d+){0,18}", str(action.get("element", ""))):
            raise ValueError("Inspecteer het venster voordat je een element bedient.")
        if not isinstance(action.get("label"), str) or len(action["label"]) > 500:
            raise ValueError("Ongeldig bedieningselement.")
    if action_type == "write" and (not isinstance(action.get("text"), str) or len(action["text"]) > 4000):
        raise ValueError("Gebruik maximaal 4.000 tekens.")
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).with_name("uia.ps1").read_text(encoding="utf-8")
    if not AUTOMATION_LOCK.acquire(blocking=False):
        raise ValueError("Jesse is nog bezig met een Windows-actie.")
    try:
        response = subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                                  env={**os.environ, "JESSE_UIA_REQUEST": json.dumps(action, ensure_ascii=True)},
                                  timeout=18, check=True, capture_output=True, creationflags=NO_CONSOLE)
        result = json.loads(response.stdout.decode("utf-8-sig"))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Windows UI Automation reageert niet op deze actie.") from exc
    finally:
        AUTOMATION_LOCK.release()
    if result.get("error"):
        raise ValueError(result["error"][:220])
    return result
