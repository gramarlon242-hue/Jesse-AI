"""Install known desktop integrations from pinned or verified Windows sources."""

import logging
import shutil
import subprocess
from threading import Event, Lock, Thread

from .apps import APPS, shortcuts
from .downloads import download_model, verified_file
from .providers import NO_CONSOLE
from .resources import Asset


PACKAGES = {
    "appflowy": "AppFlowy.AppFlowy",
    "openwhispr": "OpenWhispr.OpenWhispr",
    "cap": "CapSoftware.Cap",
}
VOICE_STUDIO = Asset(
    "VoiceStudio-0.5.8-win-x64.exe",
    "https://github.com/debpalash/VoiceStudio/releases/download/v0.5.8/VoiceStudio-0.5.8-win-x64.exe",
    232785545, "11238cb8b08ea38b9b4e8e3050cd950ee2a2d3af1856d54e5ce6fb877444ad34",
)
INSTALLABLE = ("voicestudio", *PACKAGES)


class AppInstallations:
    def __init__(self, data):
        self.folder = data / "app-installers"
        self.lock = Lock()
        self.jobs = {}
        self.running = False

    def status(self):
        with self.lock:
            return {"running": self.running, "jobs": self.jobs.copy()}

    def start(self, key):
        if not isinstance(key, str) or key not in (*INSTALLABLE, "all"):
            raise ValueError("Voor deze app is geen Windows-installatie beschikbaar.")
        keys = INSTALLABLE if key == "all" else (key,)
        with self.lock:
            if self.running:
                raise ValueError("Jesse installeert al een app.")
            self.running = True
            for item in keys:
                self.jobs[item] = {"state": "queued", "detail": "In wachtrij"}
            Thread(target=self.run, args=(keys,), daemon=True, name="jesse-app-install").start()

    def mark(self, key, state, detail):
        with self.lock:
            self.jobs[key] = {"state": state, "detail": detail}

    def run(self, keys):
        try:
            for key in keys:
                self.mark(key, "installing", "Installatie voorbereiden…")
                try:
                    if key not in shortcuts():
                        self.install(key)
                except subprocess.CalledProcessError as exc:
                    self.mark(key, "failed", f"Installatie gestopt (Windows-code 0x{exc.returncode & 0xFFFFFFFF:08X}).")
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                    logging.info("App installer %s stopped: %s", key, exc)
                    detail = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else "Windows kon de installatie niet afronden."
                    self.mark(key, "failed", detail)
                else:
                    detail = "Geïnstalleerd" if key in shortcuts() else "Setup afgerond. Kijk in het Startmenu."
                    self.mark(key, "done", detail)
        finally:
            with self.lock:
                self.running = False

    def install(self, key):
        if key == "voicestudio":
            self.folder.mkdir(exist_ok=True)
            installer = self.folder / VOICE_STUDIO.filename
            if not verified_file(installer, VOICE_STUDIO):
                download_model(VOICE_STUDIO, installer, Event(), lambda phase, text: self.mark(
                    key, "installing", "Installer downloaden · " + text.partition(" · ")[2]
                    if phase == "installing" and " · " in text else "Installer controleren…",
                ))
            command = [str(installer), "/S"]
        else:
            winget = shutil.which("winget.exe")
            if not winget:
                raise RuntimeError("Windows App Installer (WinGet) ontbreekt. Gebruik de downloadpagina.")
            command = [winget, "install", "--exact", "--id", PACKAGES[key], "--source", "winget",
                       "--silent", "--disable-interactivity", "--accept-source-agreements", "--no-upgrade"]
        self.mark(key, "installing", f"{APPS[key].name} installeren…")
        flags = NO_CONSOLE | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
        subprocess.run(command, check=True, timeout=1800, creationflags=flags,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if key == "voicestudio":
            try:
                installer.unlink()
            except OSError:
                pass
