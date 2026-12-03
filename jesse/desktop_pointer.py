"""Show the native desktop pointer only while Jesse performs visible actions."""
from contextlib import contextmanager
import logging
import subprocess
import threading


class DesktopPointer:
    def __init__(self, launcher=None, enabled=True):
        self.launcher = launcher
        self.enabled = enabled
        self.lock = threading.Lock()
        self.actions = {}
        self.process = None

    def _send(self, command):
        if not self.launcher:
            return
        try:
            if self.process is None or self.process.poll() is not None:
                if self.process is not None:
                    self.process.stdin.close()
                    self.process = None
                if command not in ("follow", "launch", "chrome"):
                    return
                self.process = subprocess.Popen(
                    [self.launcher, "--desktop-pointer"], stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            self.process.stdin.write((command + "\n").encode("ascii"))
            self.process.stdin.flush()
        except OSError:
            logging.debug("Desktop pointer unavailable", exc_info=True)
            self._close_pipe()

    def _close_pipe(self):
        if self.process:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            self.process = None

    def _active_mode(self):
        return "follow" if "follow" in self.actions.values() else next(reversed(self.actions.values()))

    def configure(self, enabled):
        with self.lock:
            self.enabled = enabled
            self._send(self._active_mode() if enabled and self.actions else "hide")

    @contextmanager
    def during(self, mode):
        if not mode or not self.launcher:
            yield
            return
        token = object()
        with self.lock:
            self.actions[token] = mode
            if self.enabled:
                self._send(self._active_mode())
        succeeded = False
        try:
            yield
            succeeded = True
        finally:
            with self.lock:
                del self.actions[token]
                if self.enabled:
                    self._send(self._active_mode() if self.actions else "idle" if succeeded else "hide")

    def close(self):
        with self.lock:
            self.enabled = False
            self._close_pipe()


def pointer_mode(kind):
    if kind in ("website", "compose", "web_search", "roblox_search", "youtube_search", "lucky"):
        return "chrome"
    if kind in ("program", "shortcut", "folder", "open_path", "roblox_game", "launch", "launcher"):
        return "launch"
    if kind in ("control", "spotify"):
        return "follow"
    return None
