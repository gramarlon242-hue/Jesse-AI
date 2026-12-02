"""Run an explicitly requested local Unsloth training job on reviewed chat examples."""
import json
import os
import subprocess
import threading
from pathlib import Path
from .providers import NO_CONSOLE

ADAPTER = "jesse-4b-lora.gguf"


def reviewed_examples(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 128:
        raise ValueError("Gebruik 1 tot 128 nagekeken voorbeelden.")
    result = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("Een voorbeeld bevat een vraag en een gewenst antwoord.")
        example = {}
        for field in ("vraag", "antwoord"):
            value = row.get(field)
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 2000:
                raise ValueError("Gebruik voor elke vraag en elk antwoord 1 tot 2000 tekens.")
            example[field] = value.strip()
        result.append(example)
    return result


class Trainer:
    def __init__(self, data, resources):
        self.folder = data / "training"
        self.path = self.folder / ADAPTER
        self.resources = resources
        self.lock = threading.Lock()
        self.process = None
        self.cancelled = False

    def status(self):
        with self.lock:
            code = self.process.poll() if self.process else None
            return {"cancelled": self.cancelled, "running": bool(self.process and code is None), "available": self.path.is_file(),
                    "error": "Training mislukt. Bekijk training/training.log in de Jesse-gegevensmap."
                    if code not in (0, None) and not self.cancelled else ""}

    def start(self, raw):
        examples = reviewed_examples(raw)
        uv = self.resources.executable("training")
        if not uv:
            raise ValueError("Download eerst de installatiehulp voor Unsloth bij Modellen.")
        with self.lock:
            if self.process and self.process.poll() is None:
                raise ValueError("Er loopt al een training.")
            self.folder.mkdir(exist_ok=True)
            data = self.folder / "voorbeelden.json"
            data.write_text(json.dumps(examples, ensure_ascii=False), encoding="utf-8")
            env = dict(os.environ, HF_HUB_DISABLE_TELEMETRY="1", WANDB_DISABLED="true",
                       HF_HUB_DISABLE_IMPLICIT_TOKEN="1", UV_CACHE_DIR=str(self.folder / "uv-cache"))
            script = Path(__file__).with_name("train_adapter.py")
            self.cancelled = False
            with (self.folder / "training.log").open("wb") as log:
                self.process = subprocess.Popen([uv, "run", "--isolated", "--no-project", "--python", "3.12",
                    "--torch-backend", "auto", "--with", "unsloth==2026.11.13", "--with", "gguf==0.19.0",
                    "python", str(script), str(data), str(self.path)], cwd=self.folder, env=env,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_CONSOLE)

    def close(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.cancelled = True
                if os.name == "nt":
                    subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(self.process.pid)],
                                   capture_output=True, creationflags=NO_CONSOLE, timeout=15)
                else:
                    self.process.terminate()
