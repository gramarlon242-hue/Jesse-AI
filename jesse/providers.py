import base64
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())
OLLAMA = "http://127.0.0.1:11434"
COMFY = "http://127.0.0.1:8188"
NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def request(base, path, data=None, timeout=10, headers=None):
    body = None if data is None else json.dumps(data).encode()
    return HTTP.open(Request(base + path, body, {"Content-Type": "application/json", **(headers or {})}),
                     timeout=timeout)


def read_json(base, path, data=None, timeout=10, headers=None):
    with request(base, path, data, timeout=timeout, headers=headers) as response:
        return json.load(response)


def hardware(root):
    memory = None
    cores = None
    gpus = []
    vram = []
    if os.name == "nt":
        cpu = os.environ.get("PROCESSOR_IDENTIFIER") or os.environ.get("PROCESSOR_ARCHITECTURE") or "onbekend"
        script = (
            "$ErrorActionPreference='Stop'; "
            "$pc=Get-CimInstance Win32_ComputerSystem; "
            "$cpus=@(Get-CimInstance Win32_Processor); "
            "$cpu=($cpus | Select-Object -First 1 -ExpandProperty Name); "
            "$cores=($cpus | Measure-Object -Property NumberOfCores -Sum).Sum; "
            "$devices=@(Get-CimInstance Win32_VideoController); "
            "$gpu=@($devices | Select-Object -ExpandProperty Name); "
            "$vram=@($devices | ForEach-Object { @{name=$_.Name;vram_mib=[math]::Floor($_.AdapterRAM/1MB)} }); "
            "@{ram=$pc.TotalPhysicalMemory;gpus=$gpu;cpu=$cpu;cores=$cores;vram=$vram}|ConvertTo-Json -Compress -Depth 3"
        )
        try:
            output = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", script],
                                             timeout=5, creationflags=NO_CONSOLE)
            details = json.loads(output)
            memory, gpus, cpu = details["ram"], details["gpus"], details["cpu"] or cpu
            cores = details.get("cores") if isinstance(details.get("cores"), int) else None
            vram = [row for row in details.get('vram', []) if isinstance(row, dict)
                    and isinstance(row.get('name'), str) and isinstance(row.get('vram_mib'), (int, float))]
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            pass
    else:
        cpu = platform.processor() or platform.machine()
        try:
            memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            limit = Path("/sys/fs/cgroup/memory.max").read_text().strip()
            if limit.isdecimal():
                memory = min(memory, int(limit))
        except (OSError, ValueError):
            pass
        try:
            info = Path("/proc/cpuinfo").read_text()
            match = re.search(r"^model name\s*:\s*(.+)$", info, re.M)
            if match:
                cpu = match[1]
            cores = len(set(re.findall(r"^physical id\s*:\s*(\d+)\s*$.*?^core id\s*:\s*(\d+)\s*$", info, re.M | re.S))) or None
        except OSError:
            pass
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            text=True, timeout=4, stderr=subprocess.DEVNULL, creationflags=NO_CONSOLE,
        )
        for line in output.splitlines():
            name, size = line.rsplit(",", 1)
            # nvidia-smi avoids the 4 GiB limit in the old WMI AdapterRAM field.
            vram = [row for row in vram if row['name'].casefold() != name.strip().casefold()]
            vram.append({"name": name.strip(), "vram_mib": int(size)})
        if not gpus:
            gpus = [gpu["name"] for gpu in vram]
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {
        "os": "Windows" if os.name == "nt" else platform.system(),
        "cpu": cpu,
        "threads": os.process_cpu_count() if hasattr(os, "process_cpu_count") else os.cpu_count(),
        "cores": cores,  # physical cores; None when unknown
        "ram_bytes": memory,
        "free_bytes": shutil.disk_usage(root).free,
        "gpus": gpus,
        "vram": vram,
    }


class Models:
    def __init__(self, llama_port, system, managed=None, vision_setup=None):
        self.llama = f"http://127.0.0.1:{llama_port}" if llama_port else None
        self.system = system
        self.managed = managed
        self.vision_setup = vision_setup

    def catalog(self):
        if self.managed:
            endpoint = self.managed.connection()
            result = []
            if endpoint:
                _, _, name, size = endpoint
                result.append({"name": name, "size": size, "source": "Jesse lokaal", "vision": False})
            if self.vision_setup and (endpoint := self.vision_setup.connection()):
                _, _, name, size = endpoint
                result.append({"name": name, "size": size, "source": "Jesse lokaal", "vision": True})
            return result
        try:
            rows = read_json(OLLAMA, "/api/tags", timeout=2)["models"]
            result = [
                {"name": row["name"], "size": row["size"], "source": "Ollama",
                 "vision": (
                     "vision" in (row.get("capabilities") or [])
                     or bool(re.match(r"^(qwen3\.5|qwen3-vl|llava|gemma4)(:|-|$)", row["name"]))
                 )}
                for row in rows
                if not row.get("remote_model") and not row.get("remote_host")
                and not re.search(r"(?:[:-]cloud)(?:$|[-:])", row["name"], re.I)
                and (not row.get("capabilities") or "completion" in row["capabilities"])
            ]
        except (OSError, KeyError, ValueError):
            result = []
        if self.llama:
            try:
                data = read_json(self.llama, "/v1/models", timeout=2)
                result.extend({"name": m["id"], "size": 0, "source": "llama.cpp", "vision": False}
                              for m in data["data"])
            except (OSError, KeyError, ValueError):
                pass
        return result

    def candidates(self, mode, vision=False):
        rows = [m for m in self.catalog() if (m["vision"] if vision else not self.managed or not m["vision"])]
        ram = self.system["ram_bytes"]
        if ram and not self.managed:
            # Leave room for the operating system, KV cache, and runtime buffers.
            budget = int(ram * 0.65)
            rows = [model for model in rows if model["size"] <= budget]
            if mode in {"auto", "balanced"}:
                vram = max((gpu["vram_mib"] for gpu in self.system["vram"]), default=0) * 1024 ** 2
                preferred = (
                    max(int(budget * 0.55), int(vram * 0.78)) if mode == "auto" else
                    min(budget, 4 * 1024 ** 3)
                )
                rows.sort(key=lambda model: (not 0 < model["size"] <= preferred, -model["size"]))
                return rows
        rows.sort(key=lambda model: (not model["size"], model["size"] if mode == "fast" else -model["size"]))
        return rows

    def stream(self, model, messages, *, structured=False, max_tokens=None, thinking=None):
        """thinking: optional callback; when given, the model reasons first and the reasoning goes there."""
        limit = max_tokens or (768 if structured else 2048)
        if model["source"] == "Ollama":
            payload = {
                "model": model["name"], "messages": messages, "stream": True, "keep_alive": "3m",
                "options": {"num_ctx": 8192, "temperature": 0.2 if structured else 0.8,
                            "num_predict": limit},
            }
            if structured:
                payload["format"] = "json"
            if re.match(r"^qwen3(\.5)?[:\-]|^deepseek-r1[:\-]", model["name"]):
                payload["think"] = bool(thinking)
            with request(OLLAMA, "/api/chat", payload, timeout=120) as response:
                for line in response:
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise RuntimeError(chunk["error"])
                    if thinking and chunk.get("message", {}).get("thinking"):
                        thinking(chunk["message"]["thinking"])
                    yield chunk.get("message", {}).get("content", "")
                    if chunk.get("done"):
                        return
        else:
            base, headers = self.llama, None
            if model["source"] == "Jesse lokaal":
                setup = self.vision_setup if model["vision"] else self.managed
                connection = setup.connection()
                if not connection:
                    raise RuntimeError("Jesses lokale model is nog niet beschikbaar.")
                base, headers, _, _ = connection
            payload = {
                "model": model["name"], "messages": messages, "stream": True,
                "max_tokens": limit,
                "temperature": 0.2 if structured else 0.8,
            }
            if structured:
                payload["response_format"] = {"type": "json_object"}
            elif model["source"] == "Jesse lokaal":
                payload["repeat_penalty"] = 1.12
            if model["source"] == "Jesse lokaal":
                payload["cache_prompt"] = True  # Reuse the fixed instructions for JSON decisions too.
            if model["name"].startswith(("Qwen3.5-", "Qwen3.8-")):
                payload["chat_template_kwargs"] = {"enable_thinking": bool(thinking)}
                if thinking:
                    payload["reasoning_format"] = "deepseek"  # reasoning arrives apart from the answer
                    payload["temperature"] = 0.6
            if model["vision"]:
                payload["temperature"] = 0.35
                payload["repeat_penalty"] = 1.16
                payload["chat_template_kwargs"] = {"enable_thinking": False}
                payload["messages"] = [
                    {"role": m["role"], "content": [{"type": "text", "text": m["content"]}, *(
                        {"type": "image_url", "image_url": {
                            "url": "data:image/" + ("jpeg" if raw.startswith("/9j/") else "png") + ";base64," + raw,
                        }}
                        for raw in m["images"]
                    )]} if m.get("images") else m for m in messages
                ]
            with request(base, "/v1/chat/completions", payload, timeout=120, headers=headers) as response:
                for line in response:
                    if not line.startswith(b"data: "):
                        continue
                    if line.strip() == b"data: [DONE]":
                        return
                    chunk = json.loads(line[6:])
                    if chunk.get("error"):
                        raise RuntimeError(chunk["error"])
                    if chunk.get("choices"):
                        delta = chunk["choices"][0]["delta"]
                        if thinking and delta.get("reasoning_content"):
                            thinking(delta["reasoning_content"])
                        yield delta.get("content") or ""
        raise RuntimeError("Het model heeft de stream voortijdig afgesloten.")


def image_context(raw):
    return base64.b64encode(raw).decode("ascii")
