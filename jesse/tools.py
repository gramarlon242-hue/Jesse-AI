import os
import secrets
import shutil
import subprocess
import time
import uuid
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlencode
from zipfile import ZipFile, ZIP_DEFLATED

from .documents import write_document
from . import media
from .providers import COMFY, NO_CONSOLE, read_json, request


TOOLS = {
    "documents": {"label": "Documenten", "field": "Documentinhoud", "button": "Document maken"},
    "images": {"label": "Afbeeldingen", "field": "Afbeeldingsprompt", "button": "Afbeelding genereren"},
    "audio": {"label": "Audio", "field": "Tekst voor voice-over", "button": "Voice-over maken"},
    "video": {"label": "Video", "field": "Tekst voor de video", "button": "MP4 maken"},
    "music": {"label": "Muziek", "field": "Sfeer en tempo", "button": "Muziek maken"},
    "transcript": {"label": "Transcriptie", "field": "Opdracht", "button": "Transcriberen"},
    "workflow": {"label": "Workflows", "field": "Tekst voor PDF en voice-over", "button": "Workflow starten"},
}


class Stopped(Exception):
    pass


def checkpoints():
    try:
        info = read_json(COMFY, "/object_info/CheckpointLoaderSimple", timeout=2)
        return info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return []


def comfy_checkpoint():
    names = checkpoints()
    configured = os.environ.get("JESSE_SD_CHECKPOINT")
    if configured:
        return configured if configured in names else None
    return next((name for name in names if "v1-5-pruned-emaonly" in name.lower()), None)


def execute(tool, text, task_id, folder, check, mode, *, kind="html", upload=None,
            resources=None, step=lambda _: None, progress=lambda _: None):
    if tool == "documents":
        target = folder / f"{task_id}.{kind}"
        check()
        write_document(target, text)
    elif tool == "images":
        target = folder / f"{task_id}.png"
        if resources and (os.name == "nt" or resources.ready("diffusion")
                          or resources.executable("diffusion") and not comfy_checkpoint()):
            need(resources, "diffusion", check, progress)
            progress("Afbeelding lokaal maken…")
            with TemporaryDirectory(dir=folder) as saved:
                media.diffusion(resources, Path(saved), target, text, check, mode)
        else:
            generate_image(text, target, check, mode)
    elif tool == "audio":
        target = folder / f"{task_id}.wav"
        voiceover(text, target, check)
    elif tool == "music":
        target = folder / f"{task_id}.wav"
        media.make_music(target, text, check)
    elif tool in ("video", "transcript", "workflow"):
        target = folder / f"{task_id}.{'mp4' if tool == 'video' else 'txt' if tool == 'transcript' else 'zip'}"
        with TemporaryDirectory(dir=folder) as saved:
            workspace = Path(saved)
            if tool == "video":
                if upload and upload["type"] not in ("image/png", "image/jpeg"):
                    raise RuntimeError("Voeg voor deze video een PNG- of JPEG-afbeelding toe.")
                need(resources, "ffmpeg", check, progress)
                media.make_video(resources, workspace, target, text, check, upload["data"] if upload else None)
            elif tool == "transcript" or upload:
                if not upload or not upload.get("demuxer"):
                    raise RuntimeError("Voeg een ondersteund audio- of videobestand toe.")
                need(resources, "ffmpeg", check, progress)
                need(resources, "whisper", check, progress)
                step("Spraak herkennen")
                text = media.transcribe(resources, workspace, upload, check)
                if tool == "transcript":
                    target.write_text(text, encoding="utf-8")
                else:
                    package_workflow(target, workspace, text, check, step, narration=False)
            else:
                package_workflow(target, workspace, text, check, step, narration=True)
    else:
        raise ValueError("Onbekende tool.")
    return target


def need(resources, name, check, step):
    if resources and resources.ready(name):
        return
    if not resources:
        raise RuntimeError("De lokale media-engine is niet beschikbaar.")
    step("Mediapakket voorbereiden")
    resources.start(name)
    previous = ""
    next_report = 0
    while True:
        check()
        row = next(item for item in resources.status() if item["id"] == name)
        if row["state"] == "ready":
            return
        if row["state"] in ("failed", "available", "missing"):
            raise RuntimeError(row["detail"] or "Het mediapakket is niet beschikbaar.")
        now = time.monotonic()
        if now >= next_report and row["detail"] != previous:
            previous = row["detail"]
            step(previous)
            next_report = now + 2
        time.sleep(0.6)


def package_workflow(target, workspace, text, check, step, narration):
    step("PDF maken")
    pdf = workspace / "document.pdf"
    write_document(pdf, text)
    companion = workspace / ("voice-over.wav" if narration else "transcript.txt")
    if narration:
        step("Voice-over maken")
        voiceover(text, companion, check)
    else:
        companion.write_text(text, encoding="utf-8")
    check()
    with ZipFile(target, "w", ZIP_DEFLATED) as bundle:
        for path in (pdf, companion):
            bundle.write(path, path.name)


def generate_image(prompt, target, check, mode):
    model = comfy_checkpoint()
    if not model:
        raise RuntimeError("Er is geen lokale beeldengine beschikbaar in deze installatie.")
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
            script_text = script.read_text(encoding="utf-8")
            command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                       "& {" + script_text + "} -InputFile $env:JESSE_VOICE_INPUT -OutputFile $env:JESSE_VOICE_OUTPUT"]
        else:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("Voice-over op Linux vereist FFmpeg met libflite.")
            command = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                       "-i", f"flite=textfile={source.name}:voice=slt", target.name]
        with subprocess.Popen(command, cwd=target.parent, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=NO_CONSOLE,
                              env={**os.environ, "JESSE_VOICE_INPUT": str(source.resolve()),
                                   "JESSE_VOICE_OUTPUT": str(target.resolve())}) as process:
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
