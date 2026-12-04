"""Resumable, verified downloads for Jesse's local models and engines."""

import hashlib
import json
import re
import shutil
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


BLOCK = 1024 * 1024
PART = 32 * BLOCK
FAST_PART = 8 * BLOCK
WORKERS = 12
NETWORK_SLOTS = threading.BoundedSemaphore(WORKERS)
PART_NAME = re.compile(r"(\d+)-(\d+)\.part")


class RangeUnavailable(Exception):
    pass


def file_size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def marker_for(path):
    return path.with_name(path.name + ".verified")


def verified_file(path, model):
    """True when the file has the expected size and SHA-256.

    Hashing a multi-gigabyte model takes seconds to minutes, so a successful check is remembered next to
    the file together with its size and modification time. Any change to the file makes the note stale
    and the full hash runs again.
    """
    try:
        stat = path.stat()
    except FileNotFoundError:
        return False
    if stat.st_size != model.size:
        return False
    note = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": model.digest}
    marker = marker_for(path)
    try:
        if json.loads(marker.read_text(encoding="utf-8")) == note:
            return True
    except (OSError, ValueError):
        pass
    with path.open("rb") as source:
        matches = hashlib.file_digest(source, "sha256").hexdigest() == model.digest
    try:
        if matches:
            marker.write_text(json.dumps(note), encoding="utf-8")
        else:
            marker.unlink(missing_ok=True)
    except OSError:
        pass
    return matches


def move_verified(partial, target):
    """Rename a finished download and keep its verification note (a rename keeps size and mtime)."""
    partial.replace(target)
    try:
        marker_for(partial).replace(marker_for(target))
    except OSError:
        pass


class Progress:
    def __init__(self, status, total, saved):
        self.status, self.total, self.saved = status, total, saved
        self.lock = threading.Lock()
        self.samples = deque([(time.monotonic(), saved)])
        self.last = 0.0
        self.advance(0)

    def advance(self, count):
        with self.lock:
            self.saved += count
            now = time.monotonic()
            if now - self.last < 0.55 and self.saved < self.total:
                return
            self.samples.append((now, self.saved))
            while len(self.samples) > 2 and now - self.samples[1][0] > 5:
                self.samples.popleft()
            first_time, first_size = self.samples[0]
            elapsed = now - first_time
            speed = (self.saved - first_size) / elapsed if elapsed > 0.3 else 0
            percent = min(100, self.saved * 100 // self.total)
            info = f"Jesse downloadt zijn model · {percent}%"
            if speed > 0:
                rate = f"{speed / 1_000_000:.1f}".replace(".", ",")
                seconds = max(1, round((self.total - self.saved) / speed))
                eta = f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"
                info += f" · {rate} MB/s"
                if percent < 100:
                    info += f" · nog ca. {eta}"
            self.status("installing", info)
            self.last = now


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    origin: int
    path: Path

    @property
    def filled(self):
        return min(self.end, self.origin + file_size(self.path))


def part_folder(target, model):
    return target.parent / (target.name + "." + model.digest[:16] + ".parts")


def spans(partial, folder, size):
    existing = {}
    if folder.is_dir():
        for path in folder.iterdir():
            match = PART_NAME.fullmatch(path.name)
            if match and path.is_file():
                start, end = map(int, match.groups())
                if 0 <= start < end <= size and file_size(path) <= end - start:
                    existing.setdefault(end, []).append((start, path))
    # Existing 32 MiB segments retain their original boundaries across upgrades.
    chunk = min(PART, FAST_PART) if (folder / "layout-8m").exists() or not folder.exists() else PART
    cursor = min(size, file_size(partial))
    while cursor < size:
        end = min(size, (cursor // chunk + 1) * chunk)
        choices = [(origin, path) for origin, path in existing.get(end, []) if origin <= cursor <= origin + file_size(path)]
        origin, path = max(choices, key=lambda item: item[0] + file_size(item[1])) if choices else (
            cursor, folder / f"{cursor}-{end}.part",
        )
        yield Span(cursor, end, origin, path)
        cursor = end


def remaining_bytes(target, model, *, parallel=False):
    partial = target.with_suffix(".part")
    if not parallel:
        return max(0, model.size - file_size(partial))
    return sum(span.end - max(span.start, span.filled) for span in spans(
        partial, part_folder(target, model), model.size,
    ))


def open_range(model, start, end=None):
    headers = {"Accept-Encoding": "identity"}
    url = model.url
    if start is not None:
        headers["Range"] = f"bytes={start}-" + (str(end - 1) if end is not None else "")
        # Each exact range gets its own redirect cache key. Some edge caches otherwise
        # return the redirect or signed range belonging to a previous request.
        if urlsplit(url).hostname == "huggingface.co":
            separator = "&" if "?" in url else "?"
            url += f"{separator}download=true&jesse_range={start}-{end or model.size}"
    return urlopen(Request(url, headers=headers), timeout=20)


def correct_range(response, model, start, end):
    return response.status == 206 and response.headers.get("Content-Range") == (
        f"bytes {start}-{end - 1}/{model.size}"
    )


def copy_count(source, target, length, stopped, progress=None):
    while length and not stopped():
        block = source.read(min(BLOCK, length))
        if not block:
            raise RuntimeError("De modeldownload is onderbroken. Probeer opnieuw om verder te gaan.")
        if target:
            target.write(block)
        if progress:
            progress.advance(len(block))
        length -= len(block)
    return length == 0


def append_span(partial, span, stopped):
    count = span.filled - span.start
    if not count:
        return
    with span.path.open("rb") as source, partial.open("ab") as output:
        source.seek(span.start - span.origin)
        copy_count(source, output, count, stopped)
    if file_size(partial) == span.end:
        span.path.unlink(missing_ok=True)


def download_parallel(model, partial, folder, stopped, status, workers):
    if not folder.exists():
        folder.mkdir()
        (folder / "layout-8m").touch()
    plan = list(spans(partial, folder, model.size))
    used = {span.path for span in plan}
    for path in folder.iterdir():
        if path not in used and PART_NAME.fullmatch(path.name) and path.is_file():
            path.unlink()
    saved = file_size(partial) + sum(max(0, span.filled - span.start) for span in plan)
    progress = Progress(status, model.size, saved)
    abort = threading.Event()

    def cancelled():
        return stopped.is_set() or abort.is_set()

    def fetch(span):
        if cancelled():
            return
        start = max(span.start, span.filled)
        if start == span.end:
            return
        for attempt in range(3):
            with NETWORK_SLOTS:
                if cancelled():
                    return
                try:
                    fetch_range(span, max(start, span.filled))
                    return
                except HTTPError as exc:
                    exc.close()
                    if exc.code in (403, 416):
                        raise RangeUnavailable() from exc
                    if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                        raise
                except (URLError, TimeoutError, ConnectionError, HTTPException):
                    if attempt == 2:
                        raise
            if span.filled == span.end or stopped.wait(2 ** attempt):
                return

    def fetch_range(span, start):
        with open_range(model, start, span.end) as response:
            if not correct_range(response, model, start, span.end):
                raise RangeUnavailable()
            with span.path.open("ab") as output:
                copy_count(response, output, span.end - start, cancelled, progress)
            if not cancelled() and response.read(1):
                span.path.unlink(missing_ok=True)
                raise RangeUnavailable()

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="jesse-download") as pool:
        try:
            for future in as_completed([pool.submit(fetch, span) for span in plan]):
                future.result()
        except BaseException:
            abort.set()
            raise
    if stopped.is_set():
        return
    for span in plan:
        append_span(partial, span, stopped.is_set)
        if stopped.is_set():
            return


def download_sequential(model, partial, stopped, status, folder=None):
    offset = file_size(partial)
    if folder and folder.is_dir():
        for span in spans(partial, folder, model.size):
            append_span(partial, span, stopped.is_set)
            if file_size(partial) < span.end or stopped.is_set():
                break
        offset = file_size(partial)
    if stopped.is_set() or offset == model.size:
        return
    progress = Progress(status, model.size, offset)
    with open_range(model, offset or None) as response:
        if response.status == 200:
            if offset and not copy_count(response, None, offset, stopped.is_set):
                return
        elif not correct_range(response, model, offset, model.size):
            raise RuntimeError("De server geeft een ongeldige downloadrange. Jesse bewaart de bestaande voortgang.")
        with partial.open("ab") as output:
            copy_count(response, output, model.size - offset, stopped.is_set, progress)
        if not stopped.is_set() and response.read(1):
            raise RuntimeError("De modeldownload heeft een onverwachte grootte.")


def download_model(model, target, stopped, status, *, workers=WORKERS):
    partial = target.with_suffix(".part")
    folder = part_folder(target, model)
    offset = file_size(partial)
    if offset >= model.size:
        if offset == model.size and verified_file(partial, model):
            move_verified(partial, target)
            if folder.is_dir():
                shutil.rmtree(folder)
            return
        partial.unlink()
    try:
        if workers > 1 and model.size - file_size(partial) >= 2 * min(FAST_PART, PART):
            try:
                download_parallel(model, partial, folder, stopped, status, workers)
            except RangeUnavailable:
                status("installing", "De server gebruikt één verbinding. Jesse hervat de download.")
                download_sequential(model, partial, stopped, status, folder)
        else:
            download_sequential(model, partial, stopped, status, folder)
    except HTTPException as exc:
        raise RuntimeError("De modeldownload is onderbroken. De voortgang is bewaard.") from exc
    if stopped.is_set():
        return
    status("starting", "Jesse controleert het gedownloade model…")
    if not verified_file(partial, model):
        partial.unlink(missing_ok=True)
        if folder.is_dir():
            shutil.rmtree(folder)
        raise RuntimeError("De modeldownload kon niet worden geverifieerd. Probeer opnieuw.")
    move_verified(partial, target)
    if folder.is_dir():
        shutil.rmtree(folder)
