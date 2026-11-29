from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import TestCase
from unittest.mock import patch
import re
import time

from jesse.downloads import download_model, file_size, part_folder, remaining_bytes


@dataclass
class Source:
    url: str
    size: int
    digest: str


class Downloads(TestCase):
    def setUp(self):
        self.buffer = bytes(range(251)) * 5600
        self.requests, self.active, self.peak = [], 0, 0
        self.ignore_ranges = False
        self.lock = Lock()
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                raw = self.headers.get("Range")
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", raw) if raw else None
                with test.lock:
                    test.requests.append(raw)
                    test.active += 1
                    test.peak = max(test.peak, test.active)
                try:
                    lo, hi = 0, len(test.buffer) - 1
                    if match and not test.ignore_ranges:
                        lo = int(match[1])
                        hi = int(match[2]) if match[2] else hi
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {lo}-{hi}/{len(test.buffer)}")
                    else:
                        self.send_response(200)
                    self.send_header("Content-Length", str(hi - lo + 1))
                    self.end_headers()
                    for index in range(lo, hi + 1, 32768):
                        self.wfile.write(test.buffer[index:min(hi + 1, index + 32768)])
                        time.sleep(0.005)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    with test.lock:
                        test.active -= 1

            def log_message(self, *_):
                pass

        host = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=host.serve_forever, daemon=True).start()
        self.addCleanup(host.server_close)
        self.addCleanup(host.shutdown)
        self.model = Source(f"http://127.0.0.1:{host.server_port}/model", len(self.buffer), sha256(self.buffer).hexdigest())
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.file = Path(temporary.name) / "model.gguf"
        self.partial = self.file.with_suffix(".part")
        span_size = patch("jesse.downloads.PART", 262144)
        span_size.start()
        self.addCleanup(span_size.stop)

    def test_parallel_resume_keeps_old_app_partial_file(self):
        start = round(len(self.buffer) * 0.34)
        self.partial.write_bytes(self.buffer[:start])
        messages = []
        download_model(self.model, self.file, Event(), lambda _, text: messages.append(text), workers=4)
        self.assertEqual(self.file.read_bytes(), self.buffer)
        self.assertTrue(self.requests)
        self.assertTrue(all(int(request.split("=")[1].split("-")[0]) >= start for request in self.requests))
        self.assertGreaterEqual(self.peak, 2)
        self.assertIn("34%", messages[0])
        self.assertFalse(self.partial.exists())
        self.assertFalse(part_folder(self.file, self.model).exists())

    def test_server_that_ignores_ranges_preserves_partial(self):
        self.ignore_ranges = True
        start = 375000
        self.partial.write_bytes(self.buffer[:start])
        stopped = Event()

        def cancel_after_fallback(_, text):
            if "één verbinding" in text:
                stopped.set()

        download_model(self.model, self.file, stopped, cancel_after_fallback, workers=4)
        self.assertEqual(self.partial.read_bytes(), self.buffer[:start])
        download_model(self.model, self.file, Event(), lambda *_: None, workers=4)
        self.assertEqual(self.file.read_bytes(), self.buffer)

    def test_reuses_partial_ranges_left_by_previous_attempt(self):
        start = 262144
        self.partial.write_bytes(self.buffer[:start])
        folder = part_folder(self.file, self.model)
        folder.mkdir()
        (folder / "262144-524288.part").write_bytes(self.buffer[262144:420000])
        (folder / "786432-1048576.part").write_bytes(self.buffer[786432:1048576])
        self.assertEqual(remaining_bytes(self.file, self.model, parallel=True),
                         len(self.buffer) - 420000 - 262144)
        download_model(self.model, self.file, Event(), lambda *_: None, workers=4)
        self.assertEqual(self.file.read_bytes(), self.buffer)
        self.assertIn("bytes=420000-524287", self.requests)
        self.assertFalse(any(request.startswith("bytes=786432-") for request in self.requests if request))
        self.assertEqual(file_size(self.partial), 0)

    def test_does_not_download_complete_valid_partial_file(self):
        self.partial.write_bytes(self.buffer)
        download_model(self.model, self.file, Event(), lambda *_: None, workers=4)
        self.assertEqual(self.file.read_bytes(), self.buffer)
        self.assertEqual(self.requests, [])

    def test_chat_and_vision_share_one_resumed_download(self):
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        from jesse.desktop_setup import DesktopSetup, Model

        asset = Model("test", "compact.gguf", "r", self.model.size, self.model.digest)
        root = self.file.parent
        vision = root / "vision"
        vision.mkdir()
        target = vision / asset.filename
        target.with_suffix(".part").write_bytes(self.buffer[:262144])
        setup = SimpleNamespace(stopped=Event(), set_status=lambda *_: None)
        with patch("jesse.desktop_setup.VISION", asset), patch.object(Model, "url", self.model.url):
            with ThreadPoolExecutor(max_workers=2) as pool:
                paths = list(pool.map(lambda _: DesktopSetup.compact_model_path(setup, root), range(2)))
        self.assertEqual(paths, [target, target])
        self.assertEqual(target.read_bytes(), self.buffer)
        self.assertEqual(len(self.requests), len(set(self.requests)))
        self.assertTrue(all(int(r.split("=")[1].split("-")[0]) >= 262144 for r in self.requests))

    def test_upgrade_keeps_old_chunks_and_fresh_download_uses_smaller_chunks(self):
        folder = part_folder(self.file, self.model)
        folder.mkdir()
        (folder / "262144-524288.part").write_bytes(self.buffer[262144:524288])
        with patch("jesse.downloads.FAST_PART", 65536):
            download_model(self.model, self.file, Event(), lambda *_: None)
            self.assertIn("bytes=0-262143", self.requests)
            self.assertNotIn("bytes=262144-524287", self.requests)
            self.assertEqual(self.file.read_bytes(), self.buffer)
            self.requests.clear()
            self.file.unlink()
            download_model(self.model, self.file, Event(), lambda *_: None)
            self.assertIn("bytes=0-65535", self.requests)
            self.assertEqual(self.file.read_bytes(), self.buffer)
