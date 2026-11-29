"""Provision and run the desktop app's own CPU language model."""

import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .downloads import BLOCK, download_model, file_size, remaining_bytes, verified_file
from .providers import NO_CONSOLE, read_json


@dataclass(frozen=True)
class Model:
    name: str
    filename: str
    revision: str
    size: int
    digest: str
    repo: str = ""

    @property
    def url(self):
        repo = self.repo or f"Qwen/{self.name}-Instruct-GGUF"
        return f"https://huggingface.co/{repo}/resolve/{self.revision}/{self.filename}"


STANDARD = Model(
    "Qwen2.5-1.5B", "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "91cad51170dc346986eccefdc2dd33a9da36ead9", 1117320736,
    "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
)
LIGHT = Model(
    "Qwen2.5-0.5B", "qwen2.5-0.5b-instruct-q4_k_m.gguf",
    "9217f5db79a29953eb74d5343926648285ec7e67", 491400032,
    "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
)
VISION_REPO = "ggml-org/Qwen3.5-0.8B-GGUF"
VISION_REVISION = "1c0b5292de5ccd62235595d1557c0d70d46c3d9d"
VISION = Model("Qwen3.5-0.8B Vision", "Qwen3.5-0.8B-Q4_0.gguf", VISION_REVISION, 563036064,
               "57d1997790d1744fba5b40a7317df71ea5e2acee28c47e78f0cce39c0703f8cf", VISION_REPO)
PROJECTOR = Model("Beeldadapter", "mmproj-Qwen3.5-0.8B-Q8_0.gguf", VISION_REVISION, 115923616,
                  "6c956be1be0cedf25f0c0452c0ec3d084608a5207ffca064f28ced88ace4d84d", VISION_REPO)


class DesktopSetup:
    def __init__(self, hardware, runtime, data, gpu_runtime=None, *, vision=False):
        self.runtime = runtime
        self.gpu_runtime = gpu_runtime
        self.device = "CPU"
        self.directory = data / "models"
        self.vision = vision
        if vision:
            self.directory /= "vision"
        self.threads = max(1, min(hardware["threads"] or 1, 6))
        self.model = VISION if vision else LIGHT
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.process = None
        self.endpoint = None
        self.worker = None
        self.state = "starting"
        self.detail = "Jesse bereidt zijn lokale taalmodel voor…"
        if not vision:
            self.install()

    def status(self):
        with self.lock:
            if self.state == "done" and self.process.poll() is not None:
                self.state = "failed"
                self.detail = "Het lokale model is gestopt. Probeer opnieuw."
            return {"state": self.state, "detail": self.detail, "model": self.model.name, "device": self.device}

    def set_status(self, state, detail):
        with self.lock:
            self.state, self.detail = state, detail

    def connection(self):
        with self.lock:
            return self.endpoint if self.state == "done" and self.process.poll() is None else None

    def install(self):
        with self.lock:
            if self.stopped.is_set() or (self.worker and self.worker.is_alive()):
                return
            if self.process and self.process.poll() is None:
                return
            self.state, self.detail = "starting", "Jesse bereidt zijn lokale taalmodel voor…"
            self.endpoint = None
            self.worker = threading.Thread(target=self.run, daemon=True)
            self.worker.start()

    def close(self):
        self.stopped.set()
        with self.lock:
            process = self.process
        if process:
            stop_process(process)

    def run(self):
        try:
            if not self.runtime.is_file():
                raise RuntimeError("De lokale modelengine ontbreekt. Installeer de nieuwste versie van Jesse opnieuw.")
            self.directory.mkdir(parents=True, exist_ok=True)
            if self.vision:
                for asset in (VISION, PROJECTOR):
                    path = self.directory / asset.filename
                    if not verified_file(path, asset):
                        path.unlink(missing_ok=True)
                        if not self.has_space(asset):
                            raise RuntimeError("Maak minstens 1 GB vrij voor het lokale beeldmodel.")
                        download_model(asset, path, self.stopped, self.set_status, workers=4)
                    if self.stopped.is_set():
                        return
                self.launch(self.directory / VISION.filename, self.runtime, "CPU")
                return
            target = self.directory / LIGHT.filename
            if not verified_file(target, LIGHT):
                target.unlink(missing_ok=True)
                try:
                    if not self.has_space(LIGHT):
                        raise RuntimeError("Er is onvoldoende vrije ruimte. Maak minstens 1 GB vrij en probeer opnieuw.")
                    download_model(LIGHT, target, self.stopped, self.set_status, workers=4)
                except (OSError, RuntimeError):
                    previous = self.directory / STANDARD.filename
                    if self.stopped.is_set() or not verified_file(previous, STANDARD):
                        raise
                    with self.lock:
                        self.model = STANDARD
                    target = previous
            if target.name == LIGHT.filename:
                with self.lock:
                    self.model = LIGHT
            if self.stopped.is_set():
                return
            if self.gpu_runtime and vulkan_available(self.gpu_runtime):
                try:
                    if self.launch(target, self.gpu_runtime, "Vulkan"):
                        return
                except (OSError, RuntimeError):
                    logging.warning("De Vulkan-engine is teruggevallen op CPU.", exc_info=True)
            self.launch(target, self.runtime, "CPU")
        except RuntimeError as exc:
            self.set_status("failed", str(exc))
        except OSError:
            logging.exception("Local desktop model setup failed")
            self.set_status("failed", "Jesse kon het model niet voorbereiden. Controleer je internetverbinding en probeer opnieuw.")

    def has_space(self, model):
        target = self.directory / model.filename
        if file_size(target) == model.size:
            return True
        remaining = remaining_bytes(target, model, parallel=True)
        return shutil.disk_usage(self.directory).free >= remaining + 250 * BLOCK

    def launch(self, target, runtime, device):
        self.set_status("starting", f"{self.model.name} lokaal starten…")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as address:
            address.bind(("127.0.0.1", 0))
            port = address.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        key = secrets.token_urlsafe(32)
        headers = {"Authorization": "Bearer " + key}
        # Keep llama.cpp from inheriting environment overrides for networking, templates, or tools.
        env = {name: value for name, value in os.environ.items() if not name.upper().startswith("LLAMA_")}
        log_path = self.directory / "engine.log"
        vision_args = ["--mmproj", str(self.directory / PROJECTOR.filename),
                       "--image-min-tokens", "1024", "--image-max-tokens", "1024"] if self.vision else []
        with self.lock, log_path.open("wb") as log:
            if self.stopped.is_set():
                return
            self.process = subprocess.Popen([
                str(runtime), "--model", str(target), "--alias", self.model.name,
                "--host", "127.0.0.1", "--port", str(port), "--api-key", key,
                "--ctx-size", "4096", "--parallel", "1", "--threads", str(self.threads),
                "--n-gpu-layers", "999" if device == "Vulkan" else "0", "--no-webui", *vision_args,
            ], cwd=runtime.parent, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=NO_CONSOLE)
            process = self.process
        deadline = time.monotonic() + (35 if device == "Vulkan" else 120)
        while not self.stopped.is_set() and time.monotonic() < deadline:
            if process.poll() is not None:
                logging.error("Local desktop model process exited with code %s", process.returncode)
                raise RuntimeError("Jesse kon zijn lokale model niet starten. Bekijk models/engine.log in je gegevensmap.")
            try:
                result = read_json(base, "/v1/models", timeout=1, headers=headers)
                if any(row.get("id") == self.model.name for row in result.get("data", [])):
                    with self.lock:
                        self.endpoint = (base, headers, self.model.name, self.model.size)
                        self.state, self.detail = "done", "Jesse is klaar om te chatten."
                        self.device = device
                    return True
            except (OSError, ValueError):
                pass
            self.stopped.wait(0.3)
        if not self.stopped.is_set():
            stop_process(process)
            raise RuntimeError("Het lokale model startte niet op tijd. Probeer opnieuw.")


def vulkan_available(runtime):
    try:
        result = subprocess.run([str(runtime), "--list-devices"], cwd=runtime.parent,
                                capture_output=True, timeout=10, creationflags=NO_CONSOLE, check=True)
        return any(re.search(rb"\bVulkan\d+\s*:", line, re.I)
                   and not re.search(rb"llvmpipe|lavapipe|software|basic render|warp", line, re.I)
                   for line in (result.stdout + result.stderr).splitlines())
    except (OSError, subprocess.SubprocessError):
        return False


def stop_process(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
