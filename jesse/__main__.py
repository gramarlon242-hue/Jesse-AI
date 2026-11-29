import argparse
import base64
import binascii
import errno
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import sys
import threading
import uuid
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .desktop_setup import DesktopSetup
from .engine import Engine
from .providers import Models, hardware
from .store import Store, now
from .tools import TOOLS, checkpoints


WEB = Path(__file__).with_name("web")
ARTIFACT = re.compile(r"[0-9a-f]{32}\.(html|png|wav)")


class DataDirectoryInUse(OSError):
    pass


class App(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, data, llama_port, desktop=False, local_runtime=None):
        try:
            super().__init__(("127.0.0.1", port), Handler)
        except OSError as exc:
            unavailable = exc.errno in (errno.EADDRINUSE, errno.EACCES, 10048, 10013)
            if not desktop or not port or not unavailable:
                raise
            logging.warning("Desktoppoort %s is niet beschikbaar. Jesse kiest een vrije lokale poort.", port)
            super().__init__(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.host = self.origin.removeprefix("http://")
        self.token = secrets.token_urlsafe(32)
        self.folder = data / "artifacts"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.store = Store(data / "jesse.sqlite3")
        self.data = data
        self.hardware = hardware(data)
        self.setup = DesktopSetup(self.hardware, local_runtime, data) if local_runtime else None
        self.models = Models(llama_port, self.hardware, self.setup)
        self.engine = Engine(self.store, self.models, self.folder, desktop and os.name == "nt")

    def server_close(self):
        try:
            if getattr(self, "setup", None):
                self.setup.close()
        finally:
            super().server_close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send(self, status, body, media="application/json; charset=utf-8", attachment=None):
        encoding = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(encoding)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        csp = (
            "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; "
            "img-src 'self' blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        self.send_header("Content-Security-Policy", csp)
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(encoding)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_DELETE(self):
        self.dispatch()

    def dispatch(self):
        if self.headers.get("Host") != self.server.host:
            self.send(403, {"error": "Deze toepassing is alleen lokaal bereikbaar."})
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin != self.server.origin:
            self.send(403, {"error": "Ongeldige herkomst."})
            return
        path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
        if self.command == "GET" and path in {"/", "/app.js", "/style.css"}:
            file = WEB / ("index.html" if path == "/" else path[1:])
            body = file.read_bytes()
            if path == "/":
                body = body.replace(b"__LOCAL_TOKEN__", self.server.token.encode())
            self.send(200, body, mimetypes.guess_type(file)[0] + "; charset=utf-8")
            return
        if not hmac.compare_digest(self.headers.get("X-Jesse-Token", "").encode(), self.server.token.encode()):
            self.send(403, {"error": "Herlaad de app om opnieuw te verbinden."})
            return
        try:
            if self.command == "GET":
                self.get_api(path, query)
            elif self.command == "POST":
                self.post_api(path)
            elif self.command == "DELETE":
                self.delete_api(path)
        except (ValueError, KeyError, TypeError, binascii.Error) as exc:
            self.send(400, {"error": str(exc) or "Ongeldige invoer."})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            logging.exception("Lokale API-fout")
            self.send(500, {"error": "Er is een lokale fout opgetreden."})

    def get_api(self, path, query):
        store = self.server.store
        if path == "/api/session":
            data = {
                "conversations": store.query("SELECT * FROM conversations ORDER BY updated DESC"),
                "tasks": store.query("SELECT * FROM tasks ORDER BY rowid DESC LIMIT 80"),
                "files": store.query("SELECT prompt,artifact FROM tasks WHERE artifact IS NOT NULL ORDER BY rowid DESC"),
                "notes": store.query("SELECT * FROM notes ORDER BY updated DESC, id DESC"),
                "tools": TOOLS,
                "desktop_setup": self.server.setup.status() if self.server.setup else None,
            }
        elif path == "/api/models":
            data = {"hardware": self.server.hardware, "models": self.server.models.catalog(),
                    "checkpoints": checkpoints(),
                    "desktop_setup": self.server.setup.status() if self.server.setup else None}
        elif path == "/api/desktop-setup" and self.server.setup:
            data = self.server.setup.status()
        elif path == "/api/history":
            conversation = key(query["id"][0])
            data = store.query("SELECT role,text,artifact FROM messages WHERE conversation=? ORDER BY id", conversation)
        elif path == "/api/activity":
            task = key(query["id"][0])
            result = store.query("SELECT * FROM tasks WHERE id=?", task)
            if not result:
                self.send(404, {"error": "Taak niet gevonden."})
                return
            rows = store.query("SELECT * FROM events WHERE task=? AND id>? ORDER BY id LIMIT 200",
                               task, int(query.get("after", ["0"])[0]))
            for row in rows:
                row["value"] = json.loads(row["value"])
            data = {"task": result[0], "events": rows}
        elif path.startswith("/api/file/"):
            name = path.rsplit("/", 1)[-1]
            if not ARTIFACT.fullmatch(name) or not store.query("SELECT id FROM tasks WHERE artifact=?", name):
                self.send(404, {"error": "Bestand niet gevonden."})
                return
            file = self.server.folder / name
            media = {".html": "text/html; charset=utf-8", ".png": "image/png", ".wav": "audio/wav"}[file.suffix]
            try:
                body = file.read_bytes()
            except FileNotFoundError:
                self.send(404, {"error": "Bestand niet gevonden."})
                return
            self.send(200, body, media, name if file.suffix == ".html" else None)
            return
        else:
            self.send(404, {"error": "Onbekend pad."})
            return
        self.send(200, data)

    def post_api(self, path):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Verwacht JSON-invoer.")
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= 8_500_000:
            raise ValueError("Ongeldige invoerlengte.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Verwacht een JSON-object.")
        engine = self.server.engine
        if path == "/api/tasks":
            prompt, conversation = clean(body.get("prompt"), 12000), key(body.get("conversation"))
            tool, mode = body.get("tool"), body.get("mode", "auto")
            if (tool is not None and (not isinstance(tool, str) or tool not in TOOLS)
                    or mode not in ("fast", "balanced", "auto", "quality")):
                raise ValueError("Ongeldige tool of prestatiemodus.")
            upload = read_attachment(body.get("attachment"))
            if upload and tool:
                raise ValueError("Bijlagen zijn beschikbaar in de chat.")
            self.send(202, {"id": engine.submit(conversation, prompt, tool, mode, upload)})
            return
        if path == "/api/control":
            task = body.get("id")
            action = body.get("action")
            if action not in ("pause", "resume", "stop") or (task is None and action != "stop"):
                raise ValueError("Ongeldige taakactie.")
            engine.control(key(task) if task is not None else None, action)
        elif path == "/api/desktop-setup" and self.server.setup:
            self.server.setup.install()
        elif path == "/api/notes":
            note_id, text = body.get("id"), clean(body.get("text"), 2000)
            if note_id is None:
                self.server.store.write("INSERT INTO notes(text,updated) VALUES(?,?)", text, now())
            else:
                self.server.store.write("UPDATE notes SET text=?,updated=? WHERE id=?", text, now(), int(note_id))
        else:
            self.send(404, {"error": "Onbekend pad."})
            return
        self.send(200, {"ok": True})

    def delete_api(self, path):
        if path.startswith("/api/conversations/"):
            self.server.engine.delete(key(path.rsplit("/", 1)[-1]))
        elif path.startswith("/api/notes/"):
            self.server.store.write("DELETE FROM notes WHERE id=?", int(path.rsplit("/", 1)[-1]))
        else:
            self.send(404, {"error": "Onbekend pad."})
            return
        self.send(200, {"ok": True})


def key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Ongeldige identificatie.")
    return value


def clean(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Vul een tekst in van 1 tot {limit} tekens.")
    return value.strip()


def read_attachment(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Ongeldige bijlage.")
    mime = value.get("type")
    if mime not in ("text/plain", "image/png", "image/jpeg"):
        raise ValueError("Gebruik een TXT-, PNG- of JPEG-bestand.")
    data = base64.b64decode(value["data"], validate=True)
    if mime == "text/plain":
        if len(data) > 12000:
            raise ValueError("Tekstbijlagen mogen maximaal 12 kB zijn.")
        data.decode("utf-8")
    elif len(data) > 6 * 1024 * 1024 or not data.startswith(
        b"\xff\xd8\xff" if mime == "image/jpeg" else b"\x89PNG\r\n\x1a\n"
    ):
        raise ValueError("Gebruik een geldige afbeelding van maximaal 6 MB.")
    return {"type": mime, "data": data}


@contextmanager
def lock_directory(data):
    data.mkdir(parents=True, exist_ok=True)
    with (data / "jesse.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            busy = exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
            windows_lock = os.name == "nt" and (exc.errno == 0 or getattr(exc, "winerror", None) == 33)
            if busy or windows_lock:
                raise DataDirectoryInUse("Deze Jesse-gegevensmap is al in gebruik.") from exc
            raise
        yield


def main():
    parser = argparse.ArgumentParser(description="Jesse AI · lokale assistent")
    default_data = (Path(os.environ["LOCALAPPDATA"]) / "JesseAI" / "data"
                    if "LOCALAPPDATA" in os.environ else Path.home() / ".local" / "share" / "jesse-ai")
    parser.add_argument("--data", type=Path, default=default_data)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--llama-port", type=int, help="Optionele lokale llama.cpp-server")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--local-runtime", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--parent-stdin", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.llama_port is not None and not 1 <= args.llama_port <= 65535:
        parser.error("--llama-port moet tussen 1 en 65535 liggen.")
    logging.basicConfig(level=logging.INFO)
    try:
        with lock_directory(args.data), App(
            args.port, args.data, args.llama_port, args.desktop, args.local_runtime,
        ) as app:
            print(app.origin, flush=True)
            if args.parent_stdin:
                def wait_for_parent():
                    sys.stdin.buffer.read(1)
                    app.shutdown()

                threading.Thread(target=wait_for_parent, daemon=True).start()
            if not args.no_open:
                threading.Thread(target=webbrowser.open, args=(app.origin,), daemon=True).start()
            app.serve_forever()
    except KeyboardInterrupt:
        pass
    except DataDirectoryInUse as exc:
        print(f"Jesse kon niet starten: {exc}", file=sys.stderr)
        return 73
    except OSError as exc:
        print(f"Jesse kon niet starten: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
