"""Click the real title-bar button on an isolated, interactive Windows CI desktop."""
import ctypes
import os
import shutil
import subprocess
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from pywinauto import Desktop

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


def wait_window(previous=0):
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        pid = window_pid()
        if pid and pid != previous:
            return pid, Desktop(backend="uia").window(class_name="webview", title="Jesse AI", process=pid)
        time.sleep(0.25)
    raise AssertionError(f"No visible window replaced PID {previous}. Current PID {window_pid()}")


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
        # Simulate the reported blank startup with a failed first navigation.
        # Only the temporary fixture is modified, the release uses the original server.
        server = folder / "jesse" / "__main__.py"
        source = server.read_text(encoding="utf-8")
        target = '        if self.command == "GET" and path in {"/",'
        assert source.count(target) == 1
        source = source.replace(target, '''        if path == "/" and not (self.server.data / "first-navigation-failed").exists():
            (self.server.data / "first-navigation-failed").touch()
            self.send(503, b"", "text/html")
            return
''' + target)
        server.write_text(source, encoding="utf-8")
        exe = folder / "JesseAI.exe"
        subprocess.run(["go", "build", "-ldflags", "-H=windowsgui -X main.appVersion=" + build.RELEASE, "-o", str(exe), "."],
                       cwd=build.HERE, check=True)
        proxy.closed = threading.Event()
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        env = dict(os.environ, LOCALAPPDATA=str(folder / "userdata"), HTTPS_PROXY=f"http://127.0.0.1:{proxy.server_port}",
                   WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=webview_runtime(folder),
                   NO_PROXY="localhost,127.0.0.1")
        window = None
        try:
            subprocess.Popen([str(exe)], env=env)
            pid, window = wait_window()
            prompt = window.child_window(title="Jouw opdracht", control_type="Edit")
            prompt.wait("visible", timeout=50)
            window.child_window(title="Jesse wordt geopend…", control_type="Text").wait_not("visible", timeout=15)
            log = Path(env["LOCALAPPDATA"]) / "JesseAI" / "desktop.log"
            assert "navigatie opnieuw proberen" in log.read_text(encoding="utf-8")
            prompt.set_edit_text("Hoeveel is 12 x 34?")
            window.child_window(title_re=r"^Verstuur.*", control_type="Button").invoke()
            answer = dict(title_re=r".*408.*", control_type="Text")
            window.child_window(**answer).wait("visible", timeout=20)
            for skip in (False, True, True, False, True):
                window.child_window(title_re=r".*Opnieuw starten$", control_type="Button").invoke()
                if skip:
                    button = window.child_window(title="Zonder update herstarten", control_type="Button")
                    button.wait("visible", timeout=3.5)
                    button.invoke()
                previous = pid
                pid, window = wait_window(previous)
                window.child_window(**answer).wait("visible", timeout=40)
                window.child_window(title="Jesse wordt geopend…", control_type="Text").wait_not("visible", timeout=15)
                print(f"Restart {previous} -> {pid}, skip={skip}, conversation recovered", flush=True)
            window.child_window(title="Sluiten", control_type="Button").invoke()
        except Exception:
            if window is not None and window.exists(timeout=1):
                window.print_control_identifiers(depth=8)
            log = Path(env["LOCALAPPDATA"]) / "JesseAI" / "desktop.log"
            if log.is_file():
                print(log.read_text(encoding="utf-8", errors="replace")[-4000:], flush=True)
            raise
        finally:
            proxy.closed.set()
            proxy.shutdown()


if __name__ == "__main__":
    test_restart()
