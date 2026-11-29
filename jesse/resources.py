"""Verified optional model and media engine downloads managed from Jesse."""

import os
import shutil
import threading
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .downloads import download_model, file_size, remaining_bytes, verified_file


@dataclass(frozen=True)
class Asset:
    filename: str
    url: str
    size: int
    digest: str


SD_MODEL = Asset(
    "v1-5-pruned-emaonly.safetensors",
    "https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/451f4fe16113bff5a5d2269ed5ad43b0592e9a14/v1-5-pruned-emaonly.safetensors",
    4265146304, "6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa",
)
IMAGE_MODEL = Asset(
    "DreamShaper8_LCM_q4_0.gguf",
    "https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf/resolve/56ac67e016b599c1eaf5be04e68980ff6bbdfa32/DreamShaper8_LCM_q4_0.gguf",
    1625373856, "a59b01541f145b1f799390922d99eb1182274e05f9e3037b7f627c5577b78866",
)
WHISPER_MODEL = Asset(
    "ggml-base-q5_1.bin",
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base-q5_1.bin",
    59707625, "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898",
)
FFMPEG = Asset(
    "ffmpeg-win64.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-29-12-41/ffmpeg-n8.1.3-1004-g8524289d26-win64-lgpl-shared-8.1.zip",
    81587771, "f20d214787c8032f8f5427e88363e4dec0eb9d41307f34c016a1c76ac466a8fe",
)
WHISPER = Asset(
    "whisper-win64.zip", "https://github.com/ggml-org/whisper.cpp/releases/download/v1.9.0/whisper-bin-x64.zip",
    5410599, "00c4304b6be363a224a4b69829df49009f74131df8c3ce6a5878b89a11cd26ef",
)
SD = Asset(
    "sd-win64.zip",
    "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1158-b3319c0/sd-master-b3319c0-bin-win-cpu-x64.zip",
    19139978, "100ddf7399cdd90df16b1d257ff71febaad041583c05df673f6234c52994e74d",
)
EMBEDDING = Asset(
    "Qwen3-Embedding-0.6B-Q8_0.gguf",
    "https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/resolve/370f27d7550e0def9b39c1f16d3fbaa13aa67728/Qwen3-Embedding-0.6B-Q8_0.gguf",
    639150592, "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439",
)
VULKAN = Asset(
    "llama-vulkan-win64.zip",
    "https://github.com/ggml-org/llama.cpp/releases/download/b12845/llama-b12845-bin-win-vulkan-x64.zip",
    39399649, "b285c881a21883a3aa61687c2b09046c54dfd423137f35b2cca651936c422693",
)

PACKS = {
    "ffmpeg": ("Video- en audio-engine", (FFMPEG,), "ffmpeg"),
    "whisper": ("Whisper-transcriptie", (WHISPER, WHISPER_MODEL), "whisper-cli"),
    "diffusion": ("Lokaal beeldmodel", (SD, IMAGE_MODEL), "sd-cli"),
    "memory": ("Semantisch zoekmodel", (EMBEDDING,), "llama-server"),
    "vulkan": ("Vulkan-versnelling voor chat", (VULKAN,), "llama-server"),
}


class Resources:
    def __init__(self, data, runtime=None):
        self.folder = data / "media"
        self.folder.mkdir(exist_ok=True)
        self.runtime = runtime
        self.lock = threading.Lock()
        self.jobs = {}

    def assets(self, name):
        assets = PACKS[name][1]
        if name == "diffusion":
            legacy = self.folder / name / SD_MODEL.filename
            model = SD_MODEL if file_size(legacy) == SD_MODEL.size else IMAGE_MODEL
            assets = (model,) if self.bundled_diffusion() else (SD, model)
        return assets if os.name == "nt" else tuple(a for a in assets if not a.filename.endswith(".zip"))

    def bundled_diffusion(self):
        if os.name == "nt" and self.runtime:
            exe = self.runtime.parent.parent / "diffusion" / "sd-cli.exe"
            if exe.is_file():
                return str(exe)
        return None

    def executable(self, name):
        command = PACKS[name][2]
        if name == "vulkan" and os.name != "nt":
            return None
        if name == "memory" and self.runtime and self.runtime.is_file():
            return str(self.runtime)
        if os.name == "nt":
            if name == "diffusion" and (bundled := self.bundled_diffusion()):
                return bundled
            installed = self.folder / name / (command + ".exe")
            return str(installed) if installed.is_file() else None
        from_env = os.environ.get("JESSE_" + name.upper() + "_BIN")
        return from_env or shutil.which(command)

    def model(self, name):
        assets = self.assets(name)
        if assets and not assets[-1].filename.endswith(".zip"):
            return self.folder / name / assets[-1].filename
        return None

    def ready(self, name):
        exe, model = self.executable(name), self.model(name)
        return bool(exe and (model is None or file_size(model) == self.assets(name)[-1].size))

    def status(self):
        with self.lock:
            return [
                {"id": name, "label": label, "size": sum(a.size for a in self.assets(name)),
                 "state": self.jobs[name][0] if name in self.jobs else
                          "ready" if self.ready(name) else "available" if os.name == "nt" or self.executable(name)
                          else "missing",
                 "detail": self.jobs[name][1] if name in self.jobs else ""}
                for name, (label, _, _) in PACKS.items() if name != "vulkan" or os.name == "nt"
            ]

    def start(self, name):
        if name not in PACKS:
            raise ValueError("Onbekend mediapakket.")
        with self.lock:
            if self.ready(name):
                return
            if name in self.jobs and self.jobs[name][0] == "downloading":
                return
            if os.name != "nt" and not self.executable(name):
                raise ValueError(f"De lokale engine {PACKS[name][2]} ontbreekt.")
            stop = threading.Event()
            self.jobs[name] = ("downloading", "Download voorbereiden…", stop)
            threading.Thread(target=self.install, args=(name, stop), daemon=True).start()

    def cancel(self, name):
        with self.lock:
            if name in self.jobs:
                self.jobs[name][2].set()

    def mark(self, name, state, text, stop):
        with self.lock:
            self.jobs[name] = (state, text, stop)

    def install(self, name, stop):
        folder = self.folder / name
        try:
            folder.mkdir(exist_ok=True)
            for asset in self.assets(name):
                path = folder / asset.filename
                if not verified_file(path, asset):
                    parallel = asset in (SD_MODEL, IMAGE_MODEL)
                    remaining = remaining_bytes(path, asset, parallel=parallel)
                    if shutil.disk_usage(folder).free < remaining + 180 * 1024 ** 2:
                        raise RuntimeError("Er is onvoldoende ruimte voor dit mediapakket.")
                    if path.exists():
                        path.unlink()
                    label = "Beeldmodel downloaden" if parallel else asset.filename
                    download_model(asset, path, stop, lambda _, text: self.mark(
                        name, "downloading", f"{label} · {text.partition(' · ')[2]}" if " · " in text else text, stop,
                    ), workers=4 if parallel else 1)
                if stop.is_set():
                    self.mark(name, "available", "Download gepauzeerd.", stop)
                    return
                if path.suffix == ".zip":
                    self.unpack(path, folder, name)
            if not self.ready(name):
                raise RuntimeError("Het mediapakket bevat geen uitvoerbare engine.")
            self.mark(name, "ready", "Gereed voor lokaal gebruik.", stop)
        except (OSError, RuntimeError, ValueError, HTTPException, BadZipFile) as exc:
            self.mark(name, "failed", str(exc)[:180], stop)

    def unpack(self, path, folder, name):
        executable = PACKS[name][2] + ".exe"
        with ZipFile(path) as archive:
            files = {Path(item.filename).name: item for item in archive.infolist()
                     if not item.is_dir() and Path(item.filename).suffix.lower() in (".exe", ".dll")}
            if executable not in files:
                raise RuntimeError("De verwachte engine ontbreekt in het archief.")
            for file, item in files.items():
                if file != executable and not file.lower().endswith(".dll"):
                    continue
                temporary = (folder / file).with_suffix(".new")
                with archive.open(item) as source, temporary.open("wb") as target:
                    shutil.copyfileobj(source, target)
                temporary.replace(folder / file)
        if self.runtime:
            for file in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
                source = self.runtime.parent / file
                if source.is_file() and not (folder / file).exists():
                    shutil.copyfile(source, folder / file)
