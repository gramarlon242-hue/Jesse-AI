"""Install and start the local model runtime from the Windows desktop app."""

import json
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .providers import OLLAMA, read_json, request


class DesktopSetup:
    def __init__(self, hardware):
        self.model = "qwen3.5:4b" if (hardware["ram_bytes"] or 0) >= 15 * 1024 ** 3 else "qwen3.5:0.8b"
        self.size = "circa 4 GB" if self.model.endswith(":4b") else "circa 1,3 GB"
        self.lock = threading.Lock()
        self.state = "idle"
        self.detail = ""
        self.worker = None
        self.start_existing()

    def status(self):
        with self.lock:
            return {"state": self.state, "detail": self.detail, "model": self.model, "size": self.size}

    def set_status(self, state, detail=""):
        with self.lock:
            self.state, self.detail = state, detail

    def start_existing(self):
        ollama = find_ollama()
        if ollama:
            self.worker = threading.Thread(target=self.start_installed, args=(ollama,), daemon=True)
            self.worker.start()

    def start_installed(self, ollama):
        self.set_status("starting", "Ollama opstarten…")
        try:
            ensure_server(ollama)
        except RuntimeError:
            pass
        finally:
            self.set_status("idle")

    def install(self):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.state, self.detail = "installing", "Lokale AI voorbereiden…"
            self.worker = threading.Thread(target=self.run, daemon=True)
            self.worker.start()

    def run(self):
        try:
            model_dir = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
            while not model_dir.is_dir() and model_dir != model_dir.parent:
                model_dir = model_dir.parent
            free = shutil.disk_usage(model_dir).free
            preferred = self.model
            if free < 3 * 1024 ** 3:
                raise RuntimeError("Er is minstens 3 GB vrije opslag nodig voor het lichte model.")
            if free < 7 * 1024 ** 3:
                preferred = "qwen3.5:0.8b"

            if not reachable():
                ollama = find_ollama()
                if not ollama:
                    self.set_status("installing", "Ollama installeren via Windows Package Manager…")
                    winget = shutil.which("winget.exe")
                    if not winget:
                        raise RuntimeError(
                            "Windows Package Manager ontbreekt. Installeer Ollama via ollama.com/download/windows "
                            "en probeer het hier opnieuw."
                        )
                    result = subprocess.run([
                        winget, "install", "--id", "Ollama.Ollama", "--exact", "--source", "winget",
                        "--accept-package-agreements", "--accept-source-agreements",
                        "--silent", "--disable-interactivity",
                    ], timeout=900, creationflags=subprocess.CREATE_NO_WINDOW,
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    ollama = find_ollama()
                    if not ollama and not reachable():
                        raise RuntimeError(
                            f"Windows Package Manager gaf code {result.returncode}. "
                            "Installeer Ollama via ollama.com/download/windows en probeer het opnieuw."
                        )
                ensure_server(ollama)

            self.pull(preferred)
            self.set_status("done", "Het lokale AI-model is klaar voor gebruik.")
        except RuntimeError as exc:
            self.set_status("failed", str(exc))
        except (OSError, subprocess.SubprocessError, ValueError):
            logging.exception("Desktop model setup failed")
            self.set_status("failed", "De lokale installatie is onderbroken. Controleer internet en probeer opnieuw.")

    def pull(self, model):
        label = f"{model} downloaden…"
        self.set_status("installing", label)
        try:
            with request(OLLAMA, "/api/pull", {"model": model, "stream": True}, timeout=120) as response:
                for line in response:
                    entry = json.loads(line)
                    if entry.get("error"):
                        raise RuntimeError("Ollama kon het model niet downloaden. Controleer internet en probeer opnieuw.")
                    if entry.get("status") == "success":
                        return
                    if entry.get("total") and entry.get("completed") is not None:
                        part = 100 * entry["completed"] // entry["total"]
                        self.set_status("installing", f"{label} Huidig onderdeel {part}%.")
        except OSError as exc:
            raise RuntimeError("De modeldownload is onderbroken. Controleer internet en probeer opnieuw.") from exc
        raise RuntimeError("De modeldownload is voortijdig afgesloten. Probeer opnieuw.")


def find_ollama():
    command = shutil.which("ollama.exe")
    if command:
        return command
    candidate = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe"
    if candidate.is_file():
        return str(candidate)
    return None


def reachable():
    try:
        return isinstance(read_json(OLLAMA, "/api/tags", timeout=2).get("models"), list)
    except (OSError, ValueError, AttributeError):
        return False


def ensure_server(ollama):
    if reachable():
        return
    if not ollama:
        raise RuntimeError("Ollama is nog niet bereikbaar. Probeer het opnieuw.")
    try:
        subprocess.Popen([ollama, "serve"], env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434",
                                                 "OLLAMA_NO_CLOUD": "1"},
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError as exc:
        raise RuntimeError("De lokale Ollama-runtime kan niet worden gestart.") from exc
    for _ in range(25):
        if reachable():
            return
        time.sleep(0.5)
    raise RuntimeError("De lokale Ollama-runtime reageert nog niet. Probeer opnieuw.")
