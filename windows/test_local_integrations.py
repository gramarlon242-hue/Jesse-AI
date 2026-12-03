"""Test exactly the Windows wheels, managed tools and E5 files used in the installed app."""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import build
sys.path.insert(0, str(build.HERE.parent))
from jesse.chrome import chrome_path
from jesse.resources import Resources
from jesse.semantic import SemanticMemory
from jesse.store import Store


def main():
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        payload = data / "payload"
        (payload / "licences").mkdir(parents=True)
        build.prepare_vec(build.verified_download(data / "vec.whl", build.SQLITE_VEC_URL, build.SQLITE_VEC_HASH), payload)
        # Native modules cannot be deleted while loaded on Windows. The model
        # integration runs in a child that exits before the staging area is removed.
        resources = Resources(data)
        for pack in ("playwright", "e5", "training", "cuda"):
            resources.install(pack, threading.Event())
            assert resources.ready(pack), resources.jobs[pack][:2]
        subprocess.run([sys.executable, __file__, str(data)], check=True)
        driver = Path(resources.executable("playwright"))
        subprocess.run([str(driver), str(build.HERE / "test_search_chrome.cjs"), str(driver.parent / "package"),
                        str(chrome_path())], check=True, timeout=60)
        cuda = Path(resources.executable("cuda"))
        assert (cuda.parent / "ggml-cuda.dll").is_file()
        assert list(cuda.parent.glob("cudart64*.dll"))
        subprocess.run([str(cuda), "--version"], cwd=cuda.parent, timeout=30, check=True)
        uv = resources.executable("training")
        for backend, filename, expected in (("cu130", "training-windows.txt", "triton-windows=="),
                                            ("cpu", "training-cpu.txt", "peft==")):
            resolved = data / (backend + "-resolved.txt")
            subprocess.run([uv, "pip", "compile", "--python-version", "3.12",
                            "--python-platform", "x86_64-pc-windows-msvc", "--torch-backend", backend,
                            "--output-file", str(resolved), str(build.HERE.parent / "jesse" / filename)],
                           check=True, timeout=180, env={**os.environ, "UV_CACHE_DIR": str(data / "uv-cache")})
            assert expected in resolved.read_text(encoding="utf-8")


def check_model(data):
    sys.path.insert(0, str(data / "payload"))
    memory = SemanticMemory(Store(data / "db"), Resources(data))
    try:
        for text in ("De fietsenmaker herstelt mijn rijwiel dinsdag.", "Mijn kat krijgt vis als avondeten."):
            memory.store.write("INSERT INTO notes(text,updated) VALUES(?,?)", text, "2026")
        assert "fietsenmaker" in memory.search("Wie repareert mijn fiets?")[0]["text"]
        assert "kat" in memory.search("Wat eet mijn poes?")[0]["text"]
    finally:
        memory.close()


if __name__ == "__main__":
    check_model(Path(sys.argv[1])) if len(sys.argv) > 1 else main()
