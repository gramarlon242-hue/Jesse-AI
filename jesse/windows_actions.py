"""User-confirmed Windows power and Recycle Bin operations."""
import ctypes
import ntpath
import os
import re
import subprocess
import uuid
from pathlib import Path


def personal_path(text):
    match = re.fullmatch(r"(.+?)\s+(?:uit|in|op) (?:mijn |het |de )?(downloads|documenten|bureaublad)", text, re.I)
    if match:
        import winreg
        name = match[1].strip(' "“”')
        if ntpath.basename(name) != name or name in ("", ".", ".."):
            raise ValueError("Geef de exacte bestandsnaam of het volledige pad.")
        keys = {"downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
                "documenten": ("Personal", "Documents"), "bureaublad": ("Desktop", "Desktop")}
        key, fallback = keys[match[2].lower()]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as folder:
                base = os.path.expandvars(winreg.QueryValueEx(folder, key)[0])
        except OSError:
            base = Path.home() / fallback
        text = str(Path(base) / name)
    text = text.strip(' "“”')
    if not re.fullmatch(r'[A-Za-z]:[\\/][^:*?"<>|\x00-\x1f]+', text) or ".." in Path(text).parts:
        raise ValueError("Welk bestand of welke map bedoel je? Geef het volledige pad of bijvoorbeeld ‘verslag.pdf uit Downloads’.")
    path = Path(text)
    if any(part.endswith((" ", ".")) for part in path.parts[1:]):
        raise ValueError("Geef de gewone Windows-naam van het bestand of de map.")
    if not path.exists():
        raise ValueError(f"Ik vind dit pad niet op je pc: {path}")
    return path


def confirm(question):
    # Yes/No, question icon, default No, foreground.
    return ctypes.windll.user32.MessageBoxW(None, question, "Jesse AI · Bevestigen", 0x10000 | 0x100 | 0x20 | 4) == 6


def recycle(path):
    """Use IFileOperation's recycle-on-delete flag and check for cancellation."""
    ole = ctypes.OleDLL("ole32")
    shell = ctypes.OleDLL("shell32")
    item, operation = ctypes.c_void_p(), ctypes.c_void_p()

    def guid(value):
        return ctypes.create_string_buffer(uuid.UUID(value).bytes_le)

    def method(obj, index, result, *args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[index])

    ole.CoInitializeEx(None, 2)
    try:
        ole.CoCreateInstance(guid("3ad05575-8857-4850-9277-11b85bdb8e09"), None, 1,
                             guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8"), ctypes.byref(operation))
        shell.SHCreateItemFromParsingName(ctypes.c_wchar_p(str(path)), None,
                                         guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), ctypes.byref(item))
        # Recycle on delete, record Undo, and stop on errors.
        method(operation, 5, ctypes.HRESULT, ctypes.c_uint32)(operation, 0x20080000 | 0x00100000)
        method(operation, 18, ctypes.HRESULT, ctypes.c_void_p, ctypes.c_void_p)(operation, item, None)
        method(operation, 21, ctypes.HRESULT)(operation)
        aborted = ctypes.c_int()
        method(operation, 22, ctypes.HRESULT, ctypes.POINTER(ctypes.c_int))(operation, ctypes.byref(aborted))
        return not aborted.value and not path.exists()
    finally:
        for obj in (item, operation):
            if obj:
                method(obj, 2, ctypes.c_ulong)(obj)
        ole.CoUninitialize()


def system_action(kind, target, check):
    if kind == "shutdown":
        if not confirm("Deze pc nu afsluiten? Sla eerst je werk op."):
            return "Afsluiten geannuleerd."
        check()
        command = Path(os.environ["SystemRoot"]) / "System32" / "shutdown.exe"
        subprocess.run([str(command), "/s", "/t", "0"], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return "Ik heb Windows gevraagd de pc af te sluiten."
    path = personal_path(target)
    protected = (Path.home(), Path(os.environ["SystemRoot"]), Path(os.environ["ProgramFiles"]))
    if any(path == root or path in root.parents for root in protected):
        raise ValueError("Kies één specifiek bestand of één map.")
    if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
        raise ValueError("Kies een bestand op een lokale vaste schijf met een Prullenbak.")
    if not confirm(f"Naar de Prullenbak verplaatsen?\n\n{path}"):
        return "Verwijderen geannuleerd."
    check()
    if not recycle(path):
        return "Windows heeft het verplaatsen naar de Prullenbak niet voltooid."
    return f"Ik heb {path.name} naar de Prullenbak verplaatst."
