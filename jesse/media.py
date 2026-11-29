"""Render and transcribe media with fixed local pipelines."""

import math
import os
import random
import re
import shutil
import subprocess
import sys
import textwrap
import time
import wave
from array import array
from pathlib import Path

from .providers import NO_CONSOLE
from .resources import IMAGE_MODEL


def run(command, check, workspace, timeout=480):
    deadline = time.monotonic() + timeout
    log = workspace / "engine.log"
    with log.open("wb") as output, subprocess.Popen(
        command, cwd=workspace, stdin=subprocess.DEVNULL, stdout=output, stderr=output,
        creationflags=NO_CONSOLE,
    ) as process:
        try:
            while process.poll() is None:
                check()
                if time.monotonic() >= deadline:
                    raise RuntimeError("De lokale media-engine bereikte de tijdslimiet.")
                time.sleep(0.15)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            raise RuntimeError("De lokale media-engine kon deze opdracht niet voltooien.")


def transcribe(resources, workspace, upload, check):
    source = workspace / "upload.media"
    source.write_bytes(upload["data"])
    wav = workspace / "spraak.wav"
    out = workspace / "transcript"
    run([resources.executable("ffmpeg"), "-nostdin", "-v", "error", "-protocol_whitelist",
         "file,pipe", "-f", upload["demuxer"], "-i", source.name,
         "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav.name], check, workspace)
    run([resources.executable("whisper"), "-m", str(resources.model("whisper")), "-f", wav.name,
         "-l", "auto", "-nt", "-otxt", "-of", out.name], check, workspace)
    text = out.with_suffix(".txt").read_text(encoding="utf-8-sig").strip()
    if not text:
        raise RuntimeError("Whisper heeft geen spraak in dit bestand herkend.")
    return text


def diffusion(resources, workspace, target, text, check, mode):
    engine = resources.executable("diffusion")
    model = resources.model("diffusion")
    size = {"fast": "384", "auto": "448", "balanced": "512", "quality": "512"}[mode]
    options = []
    if model.name == IMAGE_MODEL.filename:
        steps = {"fast": "4", "auto": "4", "balanced": "5", "quality": "8"}[mode]
        options.extend(["--sampling-method", "lcm", "--cfg-scale", "2.0"])
    else:
        steps = {"fast": "8", "auto": "12", "balanced": "16", "quality": "30"}[mode]
    decoder = Path(engine).with_name("taesd.safetensors")
    if mode in ("fast", "auto") and decoder.is_file():
        options.extend(["--taesd", str(decoder)])
    run([engine, "-m", str(model), "-p", text, "-o", str(target),
         "-W", size, "-H", size, "--steps", steps, *options], check, workspace, timeout=2400)
    with target.open("rb") as image:
        if image.read(8) != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("De beeldengine leverde geen geldig PNG-bestand op.")


def make_video(resources, workspace, target, text, check, image=None):
    captions = workspace / "tekst.txt"
    captions.write_text("\n".join(textwrap.fill(line, 47) for line in text[:350].splitlines()[:8]), encoding="utf-8")
    base = resources.executable("ffmpeg")
    font_dir = (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts" if os.name == "nt"
                else Path("/usr/share/fonts/truetype/dejavu"))
    font = next((font_dir / name for name in ("arial.ttf", "segoeui.ttf", "tahoma.ttf", "DejaVuSans.ttf")
                 if (font_dir / name).is_file()), None)
    if not font:
        raise RuntimeError("Er is geen geschikt lokaal lettertype voor deze video.")
    shutil.copyfile(font, workspace / "video.ttf")
    if image:
        filename = "beeld.png" if image.startswith(b"\x89PNG") else "beeld.jpg"
        (workspace / filename).write_bytes(image)
        source = ["-loop", "1", "-i", filename]
        frame = ("scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2,"
                 "zoompan=z='min(pzoom+0.0012,1.14)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=960x540:fps=24")
    else:
        source = ["-f", "lavfi", "-i", "color=c=0x172B33:s=960x540:r=24"]
        frame = "drawbox=x=(iw-400)/2:y=ih/2+75:w=400:h=4:color=0x9ce7cd:t=fill"
    effect = (frame + ",drawtext=fontfile=video.ttf:textfile=tekst.txt:expansion=none:"
              "fontcolor=white:fontsize=30:x=(w-text_w)/2:y=(h-text_h)/2:"
              "box=1:boxcolor=black@0.42:boxborderw=15,fade=t=in:st=0:d=0.5")
    encoder = "libopenh264" if os.name == "nt" else "libx264"
    run([base, "-nostdin", "-v", "error", *source, "-t", "6", "-vf", effect,
         "-an", "-c:v", encoder, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)], check, workspace)
    with target.open("rb") as output:
        if output.read(8)[4:] != b"ftyp":
            raise RuntimeError("De video kon niet als MP4 worden opgeslagen.")


def make_music(target, description, check):
    # Procedural composition with harmonic accompaniment, envelopes and multiple timbres.
    selected = re.search(r"\b(\d{2,3})\s*bpm\b", description, re.I)
    tempo = min(170, max(55, int(selected[1]))) if selected else (
        78 if re.search(r"rustig|slow|ambient|calm", description, re.I) else 112)
    minor = bool(re.search(r"donker|verdriet|minor|sad|dark", description, re.I))
    rng = random.Random(description)
    scale = (0, 2, 3, 5, 7, 8, 10) if minor else (0, 2, 4, 5, 7, 9, 11)
    tonic, rate = 57 + rng.randrange(8), 22050
    beat = 60 / tempo
    frames = array("h")
    for index in range(32):
        check()
        chord = (0, 4, 5, 3)[index // 8]
        melody = scale[(chord + rng.choice((0, 2, 4, 7))) % 7] + (12 if index % 4 else 0)
        lead = 440 * 2 ** ((tonic + melody - 69) / 12)
        bass = 440 * 2 ** ((tonic - 24 + scale[chord] - 69) / 12)
        duration = beat / 2
        for pos in range(int(rate * duration)):
            t = pos / rate
            envelope = min(1, t * 90) * min(1, (duration - t) * 22) * math.exp(-4 * t)
            tone = math.sin(t * lead * math.tau) * 0.48 + math.sin(t * lead * math.tau * 2) * 0.10
            low = math.sin(t * bass * math.tau) * 0.30
            pulse = math.exp(-30 * t) * math.sin(t * 72 * math.tau) * (0.18 if index % 4 == 0 else 0)
            frames.append(int(21000 * (envelope * (tone + low) + pulse)))
    with wave.open(str(target), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        if sys.byteorder != "little":
            frames.byteswap()
        audio.writeframes(frames.tobytes())
