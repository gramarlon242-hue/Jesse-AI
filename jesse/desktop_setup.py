"""Provision and run the desktop app's own CPU language model."""

import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, replace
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
COMPACT = replace(VISION, name="Qwen3.5-0.8B")
# Q4_0: llama.cpp repacks these weights for the processor's vector units at load time. Measured with the 4B on
# four cores: 6.3-6.5 -> 9.7-10.7 tokens per second while writing, the same answers in practice.
ASSISTANT = Model("Qwen3.5-2B", "Qwen3.5-2B-Q4_0.gguf", "f6d5376be1edb4d416d56da11e5397a961aca8ae",
                  1214873856, "cd70221bebaee0503e0f6717e174250cd7825aa88438b3aabec9ad55731d9bb1",
                  "unsloth/Qwen3.5-2B-GGUF")
DETAILED = Model("Qwen3.5-4B", "Qwen3.5-4B-Q4_0.gguf", "e87f176479d0855a907a41277aca2f8ee7a09523",
                 2583221408, "298fcb5fe7a77ccc79745ae24751560c5ac56874caff4bb39b1f2055bd72b8bb",
                 "unsloth/Qwen3.5-4B-GGUF")
SMART = Model("Qwen3.5-9B", "Qwen3.5-9B-Q4_0.gguf", "3885219b6810b007914f3a7950a8d1b469d598a5",
              5379417312, "17670346b4260ddcb0173965145155885024f3c9a4a24389a3370751edbcde24",
              "unsloth/Qwen3.5-9B-GGUF")
# Files from Jesse 0.7.22 and earlier: the same models, slower on a processor. They keep working until the
# faster file has arrived in the background, and are removed after that.
PREVIOUS = {
    ASSISTANT.name: replace(ASSISTANT, filename="Qwen3.5-2B-Q4_K_M.gguf", size=1280835840,
                            digest="aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"),
    DETAILED.name: replace(DETAILED, filename="Qwen3.5-4B-Q4_K_M.gguf", size=2740937888,
                           digest="00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
    SMART.name: replace(SMART, filename="Qwen3.5-9B-Q4_K_M.gguf", size=5680522464,
                        digest="03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
}
EXPERT = Model("Qwen3.8-27B", "Qwen3.8-27B-UD-Q4_K_M.gguf", "4af51b3542f775b0a8e4b310bfb3f17e01c306c9",
               16564259744, "1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529",
               "unsloth/Qwen3.8-27B-GGUF")
CHAT_MODELS = {model.name: model for model in (COMPACT, ASSISTANT, DETAILED, SMART, EXPERT)}


def model_choices(data):
    folder = data / "models"
    options = []
    for model in CHAT_MODELS.values():
        cached = file_size(folder / model.filename) == model.size or (
            model.name in PREVIOUS and file_size(folder / PREVIOUS[model.name].filename) == PREVIOUS[model.name].size)
        if not cached and model is COMPACT:
            cached = file_size(folder / "vision" / model.filename) == model.size
        options.append({"name": model.name, "size": model.size, "downloaded": cached})
    return options


def preferred_chat_model(ram, data, threads=0, graphics=False):
    folder = data / "models"
    free = shutil.disk_usage(data).free
    # The 9B model is smarter but answers about twice as slowly as the 4B on a processor alone. Automatic
    # choice takes it only with a dedicated graphics card; anyone can still pick it in the settings.
    options = ((SMART, 15), (DETAILED, 11), (ASSISTANT, 7)) if threads >= 8 and graphics else ((DETAILED, 11), (ASSISTANT, 7))
    for model, minimum in options:
        path = folder / model.filename
        older = PREVIOUS.get(model.name)
        if ram >= minimum * 1024 ** 3 and (file_size(path) == model.size or
                (older and file_size(folder / older.filename) == older.size) or
                free >= remaining_bytes(path, model, parallel=True) + 250 * BLOCK):
            return model
    return COMPACT


compact_cache_lock = threading.Lock()


def automatic_vulkan(hardware):
    """Try GPU offload when at least 2 GiB of video memory is reported. Manual choice wins."""
    software = r'microsoft basic|microsoft remote|remote display|llvmpipe|lavapipe|software|warp|virtualbox|vmware'
    return any(gpu.get('vram_mib', 0) >= 2048 and not re.search(software, gpu.get('name', ''), re.I)
               for gpu in hardware.get('vram', []))


def retire(path):
    """Remove an outdated model file and its verification note (never while that file is running)."""
    for item in (path, path.with_name(path.name + ".verified")):
        try:
            item.unlink(missing_ok=True)
        except OSError:
            logging.info("Kon %s nog niet verwijderen", item.name)


def dedicated_graphics(hardware):
    """A graphics card that runs the 9B model quickly. Windows reports at most 4 GiB in its old field, and
    integrated graphics usually report 2 GiB or less."""
    return automatic_vulkan(hardware) and any(gpu.get('vram_mib', 0) >= 3900 for gpu in hardware.get('vram', []))


def cpu_threads(hardware):
    """(generation, prompt) threads. Generation waits for memory: more threads than physical cores (or than
    eight) only get in each other's way. Reading the prompt is pure arithmetic and uses every physical core."""
    logical = hardware.get("threads") or 1
    cores = hardware.get("cores") or (logical // 2 if logical >= 8 else logical)
    cores = max(1, min(cores, logical))
    return max(1, min(cores, 8)), max(1, min(cores, 16))


class DesktopSetup:
    def __init__(self, hardware, runtime, data, gpu_runtime=None, *, vision=False, choice=None, cuda_runtime=None, adapter=None):
        self.runtime = runtime
        self.gpu_runtime = gpu_runtime
        self.adapter = adapter
        self.cuda_runtime = cuda_runtime
        self.explicit_choice = choice is not None
        self.device = "CPU"
        self.directory = data / "models"
        self.vision = vision
        if vision:
            self.directory /= "vision"
        self.threads, self.batch_threads = cpu_threads(hardware)
        self.graphics = ";".join(sorted(str(gpu) for gpu in hardware.get("gpus") or []))
        ram = hardware.get("ram_bytes") or 0
        # Two engines may run (chat and vision). Do not let each grow an 8 GiB prompt archive.
        self.cache_mib = max(128, min(1024, int(ram) // (32 * 1024**2)))
        self.preferred = VISION if vision else choice or preferred_chat_model(
            ram, data, hardware["threads"] or 0, bool(gpu_runtime or cuda_runtime) and dedicated_graphics(hardware))
        self.upgrade = None
        self.model = self.preferred
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.process = None
        self.endpoint = None
        self.worker = None
        self.state = "starting"
        self.detail = "Jesse bereidt zijn lokale taalmodel voor…"
        self.warmup = None  # set by the app: returns message lists whose fixed start is cached after launch
        if not vision:
            self.install()

    def status(self):
        with self.lock:
            if self.state == "done" and self.process.poll() is not None:
                self.state = "failed"
                self.detail = "Het lokale model is gestopt. Probeer opnieuw."
            return {"adapter": bool(self.adapter), "state": self.state, "detail": self.detail, "model": self.model.name, "device": self.device}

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
            self.model = self.preferred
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
                model_path = self.compact_model_path(self.directory.parent)
                adapter = self.directory / PROJECTOR.filename
                if not self.stopped.is_set() and not verified_file(adapter, PROJECTOR):
                    if not self.has_space(PROJECTOR):
                        raise RuntimeError("Maak meer ruimte vrij voor de lokale beeldadapter.")
                    download_model(PROJECTOR, adapter, self.stopped, self.set_status)
                if self.stopped.is_set():
                    return
                self.launch(model_path, self.runtime, "CPU")
                return
            model = self.preferred
            target = self.directory / model.filename
            pending_upgrade = None
            verified = model is not COMPACT and verified_file(target, model)
            older = PREVIOUS.get(model.name)
            if older and verified:
                retire(self.directory / older.filename)
            elif older and verified_file(self.directory / older.filename, older):
                # The same model in its earlier, slower file: chat at once and fetch the faster file meanwhile.
                pending_upgrade = (model, target)
                target, verified = self.directory / older.filename, True
            if not self.explicit_choice and not verified:
                for cached in (DETAILED, ASSISTANT, COMPACT):
                    if cached.size >= model.size:
                        continue
                    paths = [(self.directory / cached.filename, cached)]
                    if cached is COMPACT:
                        paths.append((self.directory / "vision" / cached.filename, cached))
                    if cached.name in PREVIOUS:
                        paths.append((self.directory / PREVIOUS[cached.name].filename, PREVIOUS[cached.name]))
                    available = next((path for path, variant in paths if verified_file(path, variant)), None)
                    if available:
                        pending_upgrade = (model, target)
                        with self.lock:
                            self.model = model = cached
                        target, verified = available, True
                        break
            try:
                if not verified and model is COMPACT:
                    target = self.compact_model_path(self.directory)
                elif not verified:
                    target.unlink(missing_ok=True)
                    if not self.has_space(model):
                        raise RuntimeError(f"Er is onvoldoende vrije ruimte voor {model.name}.")
                    download_model(model, target, self.stopped, self.set_status)
            except (OSError, RuntimeError):
                if self.explicit_choice:
                    raise
                fallbacks = ((DETAILED, ASSISTANT, COMPACT, STANDARD, LIGHT) if model is SMART else
                             (ASSISTANT, COMPACT, STANDARD, LIGHT) if model is DETAILED else (COMPACT, STANDARD, LIGHT))
                for fallback in fallbacks:
                    if self.stopped.is_set():
                        return
                    variants = [fallback, *([PREVIOUS[fallback.name]] if fallback.name in PREVIOUS else [])]
                    previous = next((self.directory / variant.filename for variant in variants
                                     if verified_file(self.directory / variant.filename, variant)), None)
                    if fallback is not model and previous:
                        with self.lock:
                            self.model = fallback
                        target = previous
                        break
                else:
                    raise
            if self.stopped.is_set():
                return
            for runtime, backend in ((self.cuda_runtime, "CUDA"), (self.gpu_runtime, "Vulkan")):
                if not runtime or not self.accelerator(runtime, backend):
                    continue
                try:
                    if self.launch(target, runtime, backend):
                        break
                except (OSError, RuntimeError):
                    logging.warning("%s kon het model niet starten.", backend, exc_info=True)
            else:
                self.launch(target, self.runtime, "CPU")
            if pending_upgrade and not self.stopped.is_set() and not (self.upgrade and self.upgrade.is_alive()):
                self.upgrade = threading.Thread(target=self.fetch_quietly, args=pending_upgrade, daemon=True)
                self.upgrade.start()
        except RuntimeError as exc:
            self.set_status("failed", str(exc))
        except OSError:
            logging.exception("Local desktop model setup failed")
            self.set_status("failed", "Jesse kon het model niet voorbereiden. Controleer je internetverbinding en probeer opnieuw.")

    def warm(self, base, headers):
        """Process the fixed instructions once, before the user asks anything. llama.cpp keeps them in its
        prompt cache (in the slot and in --cache-ram), so the first answer starts as fast as a follow-up."""
        try:
            prompts = self.warmup()
        except Exception:
            logging.warning("Jesse kon de opwarmprompts niet maken.", exc_info=True)
            return
        for messages in prompts:
            if self.stopped.is_set() or self.connection() is None:
                return
            payload = {"model": self.model.name, "messages": messages, "max_tokens": 1, "temperature": 0,
                       "cache_prompt": True, "stream": False}
            if self.model.name.startswith(("Qwen3.5-", "Qwen3.8-")):
                payload["chat_template_kwargs"] = {"enable_thinking": False}  # the same template as normal chat
            try:
                read_json(base, "/v1/chat/completions", payload, timeout=300, headers=headers)
            except (OSError, ValueError):
                logging.info("Opwarmen van het model is overgeslagen.", exc_info=True)
                return

    def accelerator(self, runtime, backend):
        """accelerator_available, remembered per engine file and graphics hardware: asking the drivers
        takes seconds at every start. A failed launch still falls back to the processor."""
        try:
            stat = runtime.stat()
        except OSError:
            return False
        key = f"{backend}|{runtime}|{stat.st_size}|{stat.st_mtime_ns}|{self.graphics}"
        notes = self.directory / "devices.json"
        try:
            known = json.loads(notes.read_text(encoding="utf-8"))
            if not isinstance(known, dict):
                known = {}
        except (OSError, ValueError):
            known = {}
        if isinstance(known.get(key), bool):
            return known[key]
        found = accelerator_available(runtime, backend)
        known = {name: value for name, value in known.items() if not name.startswith(backend + "|")}
        known[key] = found
        try:
            notes.write_text(json.dumps(known), encoding="utf-8")
        except OSError:
            pass
        return found

    def fetch_quietly(self, model, target):
        try:
            if self.has_space(model):
                download_model(model, target, self.stopped, lambda *_: None)
        except (OSError, RuntimeError):
            logging.info("Background download of %s did not finish", model.name)

    def compact_model_path(self, root):
        # Photo and compact chat can request the same weights simultaneously.
        with compact_cache_lock:
            paths = (root / VISION.filename, root / "vision" / VISION.filename)
            for path in paths:
                if verified_file(path, VISION):
                    return path
            target = min(paths, key=lambda path: remaining_bytes(path, VISION, parallel=True))
            if self.stopped.is_set():
                return target
            target.parent.mkdir(parents=True, exist_ok=True)
            remaining = remaining_bytes(target, VISION, parallel=True)
            if shutil.disk_usage(target.parent).free < remaining + 250 * BLOCK:
                raise RuntimeError("Maak meer ruimte vrij voor het lokale model.")
            download_model(VISION, target, self.stopped, self.set_status)
            return target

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
                "--ctx-size", "8192" if self.model in (SMART, EXPERT) else "6144" if self.model in (DETAILED, ASSISTANT) else "4096",
                "--parallel", "1", "--threads", str(self.threads), "--threads-batch", str(self.batch_threads),
                "--cache-ram", str(self.cache_mib),
                "--n-gpu-layers", "auto" if device in ("Vulkan", "CUDA") else "0", "--no-webui", *vision_args,
                *(["--lora", str(self.adapter)] if self.adapter else []),
            ], cwd=runtime.parent, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=NO_CONSOLE)
            process = self.process
        deadline = time.monotonic() + (240 if self.model is EXPERT else 120)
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
                    if self.warmup and not self.vision:
                        threading.Thread(target=self.warm, args=(base, headers), daemon=True).start()
                    return True
            except (OSError, ValueError):
                pass
            self.stopped.wait(0.3)
        if not self.stopped.is_set():
            stop_process(process)
            raise RuntimeError("Het lokale model startte niet op tijd. Probeer opnieuw.")


def accelerator_available(runtime, backend):
    try:
        result = subprocess.run([str(runtime), "--list-devices"], cwd=runtime.parent,
                                capture_output=True, timeout=10, creationflags=NO_CONSOLE, check=True)
        return any(re.search(rb"\b" + backend.encode("ascii") + rb"\d+\s*:", line, re.I)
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
