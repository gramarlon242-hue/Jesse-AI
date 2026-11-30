"""Click the real title-bar button on an isolated, interactive Windows CI desktop."""
import ctypes
import os
import shutil
import socket
import subprocess
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import Error, sync_playwright

import build


class StalledUpdateServer(BaseHTTPRequestHandler):
    def do_CONNECT(self):
        self.server.closed.wait(30)
        self.close_connection = True


def window_pid():
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = wintypes.HWND
    hwnd = user32.FindWindowW("webview", "Jesse AI")
    if hwnd and user32.IsWindowVisible(wintypes.HWND(hwnd)):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return pid.value
    return 0


def wait_window(playwright, port, previous=0):
    deadline = time.monotonic() + 55
    last_observation = "Waiting for a new native window"
    while time.monotonic() < deadline:
        pid = window_pid()
        if pid and pid != previous:
            try:
                browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=2000)
                last_observation = [p.url for context in browser.contexts for p in context.pages]
                for page in browser.contexts[0].pages:
                    if page.url.startswith("http://127.0.0.1:"):
                        page.locator("#restart-app").wait_for(state="visible", timeout=5000)
                        return pid, page
            except Error as exc:
                last_observation = str(exc)
        time.sleep(0.25)
    raise AssertionError(f"No usable window replaced PID {previous}. Current PID {window_pid()}. {last_observation}")


def webview_runtime(folder):
    locations = [Path(os.environ[name]) / "Microsoft" / "EdgeWebView" / "Application"
                 for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for attempt in range(2):
        for location in locations:
            for exe in location.glob("*/msedgewebview2.exe"):
                return str(exe.parent)
        if attempt == 0:
            setup = build.verified_download(folder / "WebViewSetup.exe", build.WEBVIEW_URL, build.WEBVIEW_SHA256)
            subprocess.run([str(setup), "/silent", "/install"], check=True, timeout=160)
    raise RuntimeError("The test desktop is missing the WebView2 runtime used by Jesse")


def test_restart():
    assert not window_pid(), "Use a clean Windows desktop for this test"
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ThreadingHTTPServer(("127.0.0.1", 0), StalledUpdateServer) as proxy:
        folder = Path(tmp)
        url = f"https://www.python.org/ftp/python/{build.PYTHON}/python-{build.PYTHON}-embed-amd64.zip"
        archive = build.verified_download(folder / "python.zip", url, build.PYTHON_SHA256, None)
        build.prepare_python(archive, folder / "runtime")
        shutil.copytree(build.HERE.parent / "jesse", folder / "jesse")
        exe = folder / "JesseAI.exe"
        subprocess.run(["go", "build", "-ldflags", "-H=windowsgui -X main.appVersion=" + build.RELEASE, "-o", str(exe), "."],
                       cwd=build.HERE, check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proxy.closed = threading.Event()
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        env = dict(os.environ, LOCALAPPDATA=str(folder / "userdata"), HTTPS_PROXY=f"http://127.0.0.1:{proxy.server_port}",
                   WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=webview_runtime(folder),
                   NO_PROXY="localhost,127.0.0.1", WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={port}")
        try:
            with sync_playwright() as playwright:
                subprocess.Popen([str(exe)], env=env)
                pid, page = wait_window(playwright, port)
                page.locator("#prompt").fill("Hoeveel is 12 × 34?")
                page.locator("#prompt").press("Enter")
                page.locator("#messages").get_by_text("408", exact=False).wait_for(timeout=15000)
                chat = page.evaluate("localStorage.getItem('jesse-conversation')")
                assert chat
                for skip in (False, True):
                    page.on("dialog", lambda dialog: dialog.accept())
                    page.locator("#restart-app").click()
                    if skip:
                        page.locator("#restart-now").click(timeout=3500)
                    previous = pid
                    pid, page = wait_window(playwright, port, previous)
                    page.locator("#messages").get_by_text("408", exact=False).wait_for(timeout=10000)
                    assert page.evaluate("localStorage.getItem('jesse-conversation')") == chat
                    print(f"Restart {previous} -> {pid}, skip={skip}, conversation recovered", flush=True)
                page.locator('[data-window-action="close"]').click()
        except Exception:
            log = Path(env["LOCALAPPDATA"]) / "JesseAI" / "desktop.log"
            if log.is_file():
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:], flush=True)
            raise
        finally:
            proxy.closed.set()
            proxy.shutdown()


if __name__ == "__main__":
    test_restart()
