import html
import os
import secrets
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

from .providers import COMFY, NO_CONSOLE, read_json, request


TOOLS = {
    "documents": {"label": "Documenten", "field": "Documentinhoud", "button": "Document maken"},
    "images": {"label": "Afbeeldingen", "field": "Afbeeldingsprompt", "button": "Afbeelding genereren"},
    "audio": {"label": "Audio", "field": "Tekst voor voice-over", "button": "Voice-over maken"},
}


class Stopped(Exception):
    pass


def checkpoints():
    try:
        info = read_json(COMFY, "/object_info/CheckpointLoaderSimple", timeout=2)
        return info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return []


def execute(tool, text, task_id, folder, check, mode):
    if tool == "documents":
        target = folder / f"{task_id}.html"
        output = (
            '<!doctype html><html lang="nl"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Jesse AI · Document</title><style>'
            'body{max-width:760px;margin:3rem auto;padding:0 1rem;color:#202a32;'
            'font:18px/1.65 system-ui}article{white-space:pre-wrap;overflow-wrap:anywhere}'
            '</style><article>' + html.escape(text) + '</article></html>'
        )
        check()
        target.write_text(output, encoding="utf-8")
    elif tool == "images":
        target = folder / f"{task_id}.png"
        generate_image(text, target, check, mode)
    elif tool == "audio":
        target = folder / f"{task_id}.wav"
        voiceover(text, target, check)
    else:
        raise ValueError("Onbekende tool.")
    return target


def generate_image(prompt, target, check, mode):
    names = checkpoints()
    model = os.environ.get("JESSE_SD_CHECKPOINT") or next(
        (name for name in names if "v1-5-pruned-emaonly" in name.lower()), None,
    )
    if not model or model not in names:
        raise RuntimeError("Start ComfyUI en installeer een compatibel SD 1.5-checkpoint. Zie README.")
    steps = {"fast": 12, "balanced": 20, "auto": 20, "quality": 30}[mode]
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": prompt}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
            "seed": secrets.randbits(32), "steps": steps, "cfg": 7, "sampler_name": "euler",
            "scheduler": "normal", "denoise": 1,
        }},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}},
    }
    check()
    generation = read_json(COMFY, "/prompt", {"prompt": graph})["prompt_id"]
    generation = str(uuid.UUID(generation))
    try:
        receive_image(generation, target, check)
    except Stopped:
        cancel_image(generation)
        raise


def cancel_image(generation):
    try:
        with request(COMFY, "/queue", {"delete": [generation]}, timeout=2):
            pass
        info = read_json(COMFY, "/system_stats", timeout=2)
        version = tuple(int(value) for value in info["system"]["comfyui_version"].split(".")[:3])
        if version >= (0, 46, 0):
            with request(COMFY, "/interrupt", {"prompt_id": generation}, timeout=2):
                pass
    except (OSError, ValueError, KeyError):
        pass


def receive_image(generation, target, check):
    deadline = time.monotonic() + 2400
    while time.monotonic() < deadline:
        check()
        history = read_json(COMFY, "/history/" + generation).get(generation)
        if history:
            if history.get("status", {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI heeft de generatie afgebroken. Controleer het ComfyUI-logboek.")
            outputs = history.get("outputs", {}).get("7", {}).get("images", [])
            if not outputs:
                raise RuntimeError("ComfyUI heeft geen afbeelding teruggegeven.")
            image = outputs[0]
            query = urlencode({key: image[key] for key in ("filename", "subfolder", "type")})
            with request(COMFY, "/view?" + query, timeout=30) as response:
                content = response.read(25 * 1024 * 1024 + 1)
            if not content.startswith(b"\x89PNG\r\n\x1a\n") or len(content) > 25 * 1024 * 1024:
                raise RuntimeError("ComfyUI heeft geen geldig PNG-bestand teruggegeven.")
            check()
            target.write_bytes(content)
            return
        time.sleep(0.5)
    raise RuntimeError("ComfyUI heeft de generatie niet binnen 40 minuten afgerond.")


def voiceover(text, target, check):
    source = target.with_suffix(".txt")
    source.write_text(text, encoding="utf-8-sig" if os.name == "nt" else "utf-8")
    try:
        if os.name == "nt":
            script = Path(__file__).with_name("speech.ps1")
            command = ["powershell.exe", "-NoProfile", "-File", str(script), str(source), str(target)]
        else:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("Voice-over op Linux vereist FFmpeg met libflite.")
            command = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                       "-i", f"flite=textfile={source.name}:voice=slt", target.name]
        with subprocess.Popen(command, cwd=target.parent, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=NO_CONSOLE) as process:
            try:
                deadline = time.monotonic() + 120
                while process.poll() is None:
                    check()
                    if time.monotonic() >= deadline:
                        raise RuntimeError("De spraakengine heeft de tijdslimiet bereikt.")
                    time.sleep(0.1)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if process.returncode:
                raise RuntimeError("De lokale spraakengine kon geen voice-over maken.")
        with target.open("rb") as wav:
            if wav.read(4) != b"RIFF":
                raise RuntimeError("De spraakengine gaf geen WAV-bestand terug.")
    finally:
        source.unlink(missing_ok=True)
