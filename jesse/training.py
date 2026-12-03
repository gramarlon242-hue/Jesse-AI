"""Run an explicitly requested local Unsloth training job on reviewed chat examples."""
import json
import os
import re
import subprocess
import sys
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

    def examples(self):
        path = self.folder / "nagekeken.json"
        if not path.exists():
            path = self.folder / "voorbeelden.json"  # Reviewed examples saved by 0.7.21.
        if not path.exists():
            return []
        rows = json.loads(path.read_text(encoding="utf-8"))
        return reviewed_examples(rows) if rows != [] else []

    def edit_example(self, operation, value):
        example, = reviewed_examples([value])
        with self.lock:
            rows = self.examples()
            if operation == "remove":
                rows = [row for row in rows if row != example]
            elif operation == "save":
                rows = [row for row in rows if row["vraag"].casefold() != example["vraag"].casefold()]
                rows = reviewed_examples([*rows, example])
            else:
                raise ValueError("Onbekende voorbeeldbewerking.")
            self.folder.mkdir(exist_ok=True)
            file = self.folder / "nagekeken.tmp"
            file.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            file.replace(self.folder / "nagekeken.json")
            return rows

    def progress(self):
        try:
            with (self.folder / "training.log").open("rb") as log:
                log.seek(max(0, log.seek(0, 2) - 8192))
                tail = log.read().decode("utf-8", errors="replace")
        except OSError:
            return ""
        stages = re.findall(r"^JESSE_PROGRESS (.{1,120})$", tail, re.M)
        return stages[-1].strip() if stages else ""

    def status(self):
        with self.lock:
            code = self.process.poll() if self.process else None
            return {"detail": self.progress() if self.process and code is None else "", "cancelled": self.cancelled, "running": bool(self.process and code is None), "available": self.path.is_file(),
                    "error": "Training mislukt. Bekijk training/training.log in de Jesse-gegevensmap."
                    if code not in (0, None) and not self.cancelled else ""}

    def start(self, raw=None):
        uv = self.resources.executable("training")
        if not uv:
            raise ValueError("Download eerst de installatiehulp voor eigen training bij Modellen.")
        with self.lock:
            if self.process and self.process.poll() is None:
                raise ValueError("Er loopt al een training.")
            examples = reviewed_examples(self.examples() if raw is None else raw)
            self.folder.mkdir(exist_ok=True)
            data = self.folder / "voorbeelden.json"
            snapshot = data.with_suffix(".tmp")
            snapshot.write_text(json.dumps(examples, ensure_ascii=False), encoding="utf-8")
            snapshot.replace(data)
            env = dict(os.environ, PYTHONIOENCODING="utf-8", HF_HUB_DISABLE_TELEMETRY="1", WANDB_DISABLED="true",
                       HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HF_HOME=str(self.folder / "model-cache"),
                       UV_CACHE_DIR=str(self.folder / "uv-cache"))
            script = Path(__file__).with_name("train_adapter.py")
            self.cancelled = False
            with (self.folder / "training.log").open("wb") as log:
                self.process = subprocess.Popen([sys.executable, str(script), "--prepare", uv, str(data), str(self.path)],
                    cwd=self.folder, env=env,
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
