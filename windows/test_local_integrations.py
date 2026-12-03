"""Test exactly the Windows wheels, managed tools and E5 files used in the installed app."""
import os
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch
from pathlib import Path

import build
sys.path.insert(0, str(build.HERE.parent))
from jesse.computer import automate
from jesse.chrome import chrome_path
from jesse.chrome_search import ChromeSearch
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
        check_visible_session(resources, driver)
        check_spotify_player(driver)
        if os.getenv("JESSE_TEST_PUBLIC_CHROME") == "1":
            test_public_search(resources)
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


def check_visible_session(resources, driver):
    # Both sides of the real UTF-8 protocol run. Only the sites' responses are fixtures.
    launch = subprocess.Popen
    def fixture_driver(args, **kwargs):
        args = [*args[:2], str(build.HERE / "test_search_chrome.cjs")]
        return launch(args, env={**os.environ, "JESSE_TEST_PLAYWRIGHT": str(driver.parent / "package")}, **kwargs)
    session = ChromeSearch(resources)
    try:
        with patch("jesse.chrome_search.subprocess.Popen", side_effect=fixture_driver):
            assert session.open("google", "fietsen & België")["kind"] == "results"
            def stop_before_selection(stage):
                if "selecteren" in stage:
                    raise InterruptedError("test")
            try:
                session.open("youtube", "fiets", progress=stop_before_selection)
            except ValueError:
                pass  # The cancelled tab must not prevent use of the same session.
            else:
                raise AssertionError("Stop was not observed")
            answer = session.open("youtube_newest", "Makers")
            assert answer["url"].endswith("B1234567890") and answer["label"] == "Nieuwe video", answer
    finally:
        session.close()


def check_spotify_player(driver):
    with subprocess.Popen([str(driver), str(build.HERE / "test_spotify_player.cjs"), str(driver.parent / "package"),
                           str(chrome_path())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as player:
        try:
            def visit(host):
                player.stdin.write(host + "\n")
                player.stdin.flush()
                assert player.stdout.readline().strip() == "ready"
            def act(direction):
                return automate({"action": "spotify", "transport": direction})
            visit("example.org")
            assert act("next")["state"] == "absent", "An unrelated page named Spotify must not receive a click"
            visit("open.spotify.com")
            result = act("next")
            assert result["state"] == "changed" and "Tweede lied" in result["title"], result
            for direction, state in (("pause", "confirmed"), ("pause", "already"), ("resume", "confirmed")):
                result = act(direction)
                assert result["state"] == state, result
            print("Confirmed Spotify cursor, correct transport, pause, resume and unrelated-tab isolation", flush=True)
        finally:
            player.stdin.close()
            try:
                player.wait(timeout=10)
            except subprocess.TimeoutExpired:
                player.kill()


def test_public_search(resources):
    session = ChromeSearch(resources)
    try:
        for mode, query in (("google", "fietsen in Gent"), ("youtube", "MrBeast")):
            def progress(text):
                if "keuze" in text:
                    raise ValueError("Interactieve toestemming nodig.")
            try:
                reply = session.open(mode, query, progress=progress)
                print("Public Chrome", mode, reply["kind"], reply["url"], flush=True)
            except ValueError as exc:
                print("Public Chrome", mode, "onbevestigd:", exc, flush=True)
    finally:
        session.close()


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
