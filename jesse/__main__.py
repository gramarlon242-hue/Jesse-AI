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
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .browser import read_page, website
from .app_installs import AppInstallations
from .apps import app_catalog, open_app, save_address
from .chrome import open_chrome
from .chrome_search import ChromeSearch, MODES
from .computer import automate
from . import __version__
from .desktop_pointer import DesktopPointer
from .desktop_setup import CHAT_MODELS, DETAILED, DesktopSetup, automatic_vulkan, model_choices
from .documents import FORMATS
from .engine import Engine, attachment_image, attachment_file
from .document_input import MIMES as DOCUMENT_MIMES, MAX_BYTES, upload_info
from .memory import notes_search
from .semantic import SemanticMemory
from .training import Trainer
from .providers import Models, NO_CONSOLE, hardware
from .resources import Resources
from .store import Store, now
from .tools import TOOLS, checkpoints
from .vault import crypt, expire_clipboard, put_on_clipboard
from .workspace import BACKUP, Workspace


WEB = Path(__file__).with_name("web")
MEDIA = {**FORMATS, **DOCUMENT_MIMES, "png": "image/png", "jpg": "image/jpeg", "wav": "audio/wav", "mp4": "video/mp4",
         "zip": "application/zip", "txt": "text/plain; charset=utf-8"}
ARTIFACT = re.compile(r"[0-9a-f]{32}(?:\.(" + "|".join(MEDIA) + r")|-input\.(?:png|jpg|" + '|'.join(DOCUMENT_MIMES) + r"))")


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
        self.desktop = desktop and os.name == "nt"
        self.app_installs = AppInstallations(data)
        self.resources = Resources(data, local_runtime)
        gpu = self.resources.executable("vulkan") if self.desktop and self.setting("vulkan") else None
        if self.desktop and local_runtime and self.setting('vulkan') and not gpu:
            # A small verified runtime downloads in the background. Chat can keep using CPU until it is ready.
            self.resources.start('vulkan')
            gpu = self.resources.folder / 'vulkan' / 'llama-server.exe'
        self.trainer = Trainer(data, self.resources)
        self.semantic = SemanticMemory(self.store, self.resources)
        self.chat_choice = self.saved_model()
        choice = CHAT_MODELS.get(self.chat_choice)
        adapter = None
        if self.chat_choice == "trained" and self.trainer.path.is_file():
            choice, adapter = DETAILED, self.trainer.path
        cuda = self.resources.executable("cuda") if self.desktop and self.setting("cuda") else None
        self.setup = DesktopSetup(self.hardware, local_runtime, data, Path(gpu) if gpu else None,
                                  choice=choice, cuda_runtime=Path(cuda) if cuda else None,
                                  adapter=adapter) if local_runtime else None
        self.vision_setup = DesktopSetup(self.hardware, local_runtime, data, vision=True) if local_runtime else None
        self.models = Models(llama_port, self.hardware, self.setup, self.vision_setup)
        self.plugins = data / "plugins"
        self.plugins.mkdir(exist_ok=True)
        self.launcher = os.environ.get("JESSE_DESKTOP_EXECUTABLE") if self.desktop else None
        self.pointer = DesktopPointer(self.launcher, not self.setting("hide_desktop_pointer"))
        self.engine = Engine(self.store, self.models, self.folder, self.desktop, self.resources, self.pointer)
        self.engine.semantic = self.semantic
        if self.setup:
            self.setup.warmup = self.engine.warm_prompts  # the first answer reuses the cached instructions
        self.chrome_search = ChromeSearch(self.resources)
        if self.desktop:
            self.engine.chrome_search = self.chrome_search
        self.workspace = Workspace(self.store, self.engine, data)
        if self.desktop:
            from .installed import warmup
            warmup()

    def saved_model(self):
        rows = self.store.query("SELECT value FROM settings WHERE key='chat_model'")
        return rows[0]["value"] if rows else "auto"

    def setting(self, key):
        rows = self.store.query('SELECT value FROM settings WHERE key=?', key)
        if rows:
            return rows[0]['value'] == '1'
        return key == 'vulkan' and automatic_vulkan(self.hardware)

    def server_close(self):
        try:
            if getattr(self, "chrome_search", None):
                self.chrome_search.close()
            if getattr(self, "pointer", None):
                self.pointer.close()
            if getattr(self, "workspace", None):
                self.workspace.close()
            if getattr(self, "desktop", False):
                expire_clipboard()
            if getattr(self, "setup", None):
                self.setup.close()
            if getattr(self, "semantic", None):
                self.semantic.close()
            if getattr(self, "trainer", None):
                self.trainer.close()
            if getattr(self, "vision_setup", None):
                self.vision_setup.close()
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
            "frame-src 'self' blob:; frame-ancestors 'none'; form-action 'self'"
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
        if self.command == "GET" and path in {"/", "/app.js", "/workspace.js", "/style.css", "/logo.png"}:
            file = WEB / ("index.html" if path == "/" else path[1:])
            body = file.read_bytes()
            if path == "/":
                body = body.replace(b"__LOCAL_TOKEN__", self.server.token.encode())
                body = body.replace(b"__APP_VERSION__", __version__.encode("ascii"))
                background = self.server.setting("background")
                body = body.replace(b"__BACKGROUND__", b"enabled" if background else b"disabled")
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
                "conversations": store.query("SELECT c.*,p.project FROM conversations c "
                                             "LEFT JOIN project_chats p ON p.conversation=c.id ORDER BY c.updated DESC"),
                "tasks": store.query("SELECT * FROM tasks ORDER BY rowid DESC LIMIT 80"),
                "files": store.query("SELECT COALESCE(d.name,m.text) AS prompt,m.artifact FROM messages m "
                                     "LEFT JOIN document_inputs d ON d.artifact=m.artifact "
                                     "WHERE m.artifact IS NOT NULL ORDER BY m.id DESC"),
                "notes": store.query("SELECT * FROM notes ORDER BY updated DESC, id DESC"),
                "tools": TOOLS,
                "desktop_setup": self.server.setup.status() if self.server.setup else None,
                "desktop": self.server.desktop,
                "desktop_pointer": self.server.pointer.enabled,
                "plugins": bool(self.server.launcher),
                "projects": store.query("SELECT * FROM projects ORDER BY name"),
            }
        elif path == "/api/apps" and self.server.desktop:
            data = app_catalog(store)
        elif path == "/api/app-installs" and self.server.desktop:
            data = self.server.app_installs.status()
        elif path == "/api/models":
            data = {"hardware": self.server.hardware, "models": self.server.models.catalog(),
                    "checkpoints": [] if self.server.desktop else checkpoints(),
                    "vulkan": self.server.setting("vulkan"), "cuda": self.server.setting("cuda"),
                    "chat_choice": self.server.saved_model(),
                    "choices": model_choices(self.server.data),
                    "training": self.server.trainer.status(),
                    "desktop_setup": self.server.setup.status() if self.server.setup else None}
        elif path == "/api/training-examples" and self.server.desktop:
            data = self.server.trainer.examples()
        elif path == "/api/resources":
            data = self.server.resources.status()
        elif path == "/api/workspace":
            data = {"schedules": store.query("SELECT * FROM schedules ORDER BY enabled DESC,due"),
                    "backups": self.server.workspace.backups(), "background": self.server.setting("background")}
        elif path == "/api/plugins" and self.server.launcher:
            data = [{"id": path.stem, "name": path.with_suffix(".name").read_text(encoding="utf-8")}
                    for path in self.server.plugins.glob("*.wasm")
                    if re.fullmatch(r"[0-9a-f]{32}", path.stem) and path.with_suffix(".name").is_file()]
        elif path == "/api/accounts" and self.server.desktop:
            data = store.query("SELECT a.id,a.name,a.url,a.username,p.account IS NOT NULL AS can_fill "
                               "FROM accounts a LEFT JOIN account_permissions p ON p.account=a.id ORDER BY name")
        elif path == "/api/desktop-setup" and self.server.setup:
            data = self.server.setup.status()
        elif path == "/api/history":
            conversation = key(query["id"][0])
            data = store.query("SELECT m.role,m.text,m.artifact,d.name AS attachment_name FROM messages m "
                               "LEFT JOIN document_inputs d ON d.artifact=m.artifact "
                               "WHERE m.conversation=? ORDER BY m.id", conversation)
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
        elif path.startswith("/api/backups/"):
            name = path.rsplit("/", 1)[-1]
            if not BACKUP.fullmatch(name):
                raise ValueError("Onbekende back-up.")
            self.deliver_file(self.server.workspace.path / name, "application/zip", name)
            return
        elif path.startswith("/api/file/"):
            name = path.rsplit("/", 1)[-1]
            if not ARTIFACT.fullmatch(name) or not store.query(
                "SELECT artifact FROM tasks WHERE artifact=? UNION SELECT artifact FROM messages WHERE artifact=?",
                name, name,
            ):
                self.send(404, {"error": "Bestand niet gevonden."})
                return
            file = self.server.folder / name
            self.deliver_file(file, MEDIA[file.suffix[1:]], name)
            return
        else:
            self.send(404, {"error": "Onbekend pad."})
            return
        self.send(200, data)

    def deliver_file(self, file, media, name):
        try:
            source = file.open("rb")
        except FileNotFoundError:
            self.send(404, {"error": "Bestand niet gevonden."})
            return
        with source:
            self.send_response(200)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            shutil.copyfileobj(source, self.wfile, length=1024 * 1024)

    def post_api(self, path):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Verwacht JSON-invoer.")
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= 28_000_000:
            raise ValueError("Ongeldige invoerlengte.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Verwacht een JSON-object.")
        engine = self.server.engine
        if path == "/api/tasks":
            conversation = key(body.get("conversation"))
            tool, mode = body.get("tool"), body.get("mode", "auto")
            if (tool is not None and (not isinstance(tool, str) or tool not in TOOLS)
                    or mode not in ("fast", "balanced", "auto", "quality")):
                raise ValueError("Ongeldige tool of prestatiemodus.")
            upload = read_attachment(body.get("attachment"))
            raw_prompt = body.get("prompt")
            if not tool and attachment_image("", upload) and isinstance(raw_prompt, str) and not raw_prompt.strip():
                raw_prompt = "Wat zie je op deze foto?"
            if not tool and upload and upload.get('document') and isinstance(raw_prompt, str) and not raw_prompt.strip():
                raw_prompt = 'Vat dit document samen en noem de belangrijkste punten.'
            prompt = clean(raw_prompt, 12000)
            if upload and tool and not (
                tool in ("transcript", "workflow") and upload.get("demuxer")
                or tool == "video" and upload["type"] in ("image/png", "image/jpeg")
            ):
                raise ValueError("Dit bestandstype past niet bij het geselecteerde hulpmiddel.")
            kind = body.get("format")
            if kind is not None and (not isinstance(kind, str) or kind not in FORMATS or tool != "documents"):
                raise ValueError("Onbekend documentformaat.")
            project = body.get("project")
            if project is not None and (type(project) is not int
                                        or not self.server.store.query("SELECT id FROM projects WHERE id=?", project)):
                raise ValueError("Dit project is niet meer beschikbaar.")
            task = engine.submit(conversation, prompt, tool, mode, upload, kind, project)
            self.send(202, {"id": task, "image": attachment_image(task, upload), "file": attachment_file(task, upload),
                            "attachment_name": upload.get('name') if upload else None, "prompt": prompt})
            return
        if path == "/api/control":
            task = body.get("id")
            action = body.get("action")
            if action not in ("pause", "resume", "stop") or (task is None and action != "stop"):
                raise ValueError("Ongeldige taakactie.")
            engine.control(key(task) if task is not None else None, action)
        elif path == "/api/desktop-setup" and self.server.setup:
            self.server.setup.install()
        elif path == "/api/resources":
            if body.get("action") == "cancel":
                self.server.resources.cancel(body["id"])
            else:
                self.server.resources.start(body["id"])
        elif path == "/api/browser":
            self.send(200, read_page(clean(body.get("url"), 2048)))
            return
        elif path == "/api/browser-open" and self.server.desktop:
            with self.server.pointer.during("chrome"):
                open_chrome(website(clean(body.get("url"), 2048)))
        elif path == "/api/apps" and self.server.desktop:
            action = body.get("action", "open")
            if action == "configure":
                save_address(self.server.store, body.get("id"), body.get("address"))
            elif action == "install":
                self.server.app_installs.start(body.get("id"))
            else:
                open_app(self.server.store, body.get("id"), action, pointer=self.server.pointer)
        elif path == "/api/computer" and self.server.desktop:
            follow = body.get("action") in ("click", "write") and body.get("cursor") is True
            with self.server.pointer.during("follow" if follow else None):
                self.send(200, automate(body))
            return
        elif path == "/api/search-chrome" and self.server.desktop:
            if body.get("site") not in MODES:
                raise ValueError("Kies een zoekactie uit de lijst.")
            with self.server.pointer.during("chrome"):
                result = self.server.chrome_search.open(body.get("site"), clean(body.get("query"), 500))
            self.send(200, result)
            return
        elif path == "/api/chat-model" and self.server.setup:
            name = body.get("name")
            if name == "trained" and not self.server.trainer.path.is_file():
                raise ValueError("Train eerst een eigen adapter.")
            if not isinstance(name, str) or name not in ("trained", "auto") and name not in CHAT_MODELS:
                raise ValueError("Onbekend chatmodel.")
            self.server.store.write("INSERT OR REPLACE INTO settings VALUES('chat_model',?)", name)
        elif path == "/api/training-examples" and self.server.desktop:
            self.send(200, self.server.trainer.edit_example(body.get("operation"), body.get("example")))
            return
        elif path == "/api/train" and self.server.desktop:
            self.server.trainer.start(body.get("examples"))
        elif path == "/api/train-stop" and self.server.desktop:
            self.server.trainer.close()
        elif path == "/api/cuda" and self.server.desktop:
            enabled = body.get("enabled")
            if type(enabled) is not bool:
                raise ValueError("Kies of CUDA gebruikt wordt.")
            if enabled:
                self.server.resources.start("cuda")
            self.server.store.write("INSERT OR REPLACE INTO settings VALUES('cuda',?)", "1" if enabled else "0")
        elif path == "/api/note-search" and self.server.resources.ready("e5"):
            self.send(200, self.server.semantic.search(clean(body.get("query"), 800)))
            return
        elif path == "/api/note-search":
            self.send(200, notes_search(self.server.store, self.server.resources, clean(body.get("query"), 800)))
            return
        elif path == "/api/desktop-pointer" and self.server.desktop:
            enabled = body.get("enabled")
            if type(enabled) is not bool:
                raise ValueError("Kies of de Jesse-cursor zichtbaar is.")
            self.server.store.write("INSERT OR REPLACE INTO settings VALUES('hide_desktop_pointer',?)",
                                    "0" if enabled else "1")
            self.server.pointer.configure(enabled)
        elif path == "/api/background" and self.server.desktop:
            if type(body.get("enabled")) is not bool:
                raise ValueError("Kies of Jesse in de achtergrond blijft draaien.")
            self.server.store.write("INSERT OR REPLACE INTO settings VALUES('background',?)",
                                    "1" if body["enabled"] else "0")
        elif path == "/api/graphics" and self.server.desktop:
            if type(body.get("enabled")) is not bool:
                raise ValueError("Kies of je Vulkan-versnelling wilt gebruiken.")
            self.server.store.write("INSERT OR REPLACE INTO settings VALUES('vulkan',?)",
                                    "1" if body["enabled"] else "0")
            if body["enabled"]:
                self.server.resources.start("vulkan")
        elif path == "/api/plugins" and self.server.launcher:
            name = clean(body.get("name"), 90)
            code = base64.b64decode(body["data"], validate=True)
            if len(code) > 2 * 1024 ** 2 or not code.startswith(b"\0asm\x01\0\0\0"):
                raise ValueError("Gebruik een WebAssembly/WASI-module van maximaal 2 MB.")
            path = self.server.plugins / uuid.uuid4().hex
            path.with_suffix(".wasm").write_bytes(code)
            path.with_suffix(".name").write_text(name, encoding="utf-8")
        elif path == "/api/plugin-run" and self.server.launcher:
            source = self.server.plugins / (key(body.get("id")) + ".wasm")
            text = body.get("text", "")
            if not isinstance(text, str) or len(text.encode()) > 16000 or not source.is_file():
                raise ValueError("Kies een beschikbare plugin en gebruik maximaal 16 kB invoer.")
            try:
                response = subprocess.run([self.server.launcher, "--run-plugin", str(source)],
                                          input=text.encode(), capture_output=True, timeout=10,
                                          creationflags=NO_CONSOLE)
            except (OSError, subprocess.SubprocessError) as exc:
                raise ValueError("De plugin kon niet worden uitgevoerd.") from exc
            if response.returncode:
                raise ValueError("De plugin is gestopt. Controleer of het een WASI-opdrachtregelmodule is.")
            self.send(200, {"text": response.stdout.decode("utf-8", "replace")})
            return
        elif path == "/api/projects":
            self.server.store.write("INSERT INTO projects(name,created) VALUES(?,?)",
                                    clean(body.get("name"), 90), now())
        elif path == "/api/project-chats":
            conversation = key(body.get("conversation"))
            project = body.get("project")
            if not self.server.store.query("SELECT id FROM conversations WHERE id=?", conversation):
                raise ValueError("Dit gesprek bestaat nog niet.")
            if project is None:
                self.server.store.write("DELETE FROM project_chats WHERE conversation=?", conversation)
            elif type(project) is int and self.server.store.query("SELECT id FROM projects WHERE id=?", project):
                self.server.store.write("INSERT INTO project_chats VALUES(?,?) ON CONFLICT(conversation) "
                                        "DO UPDATE SET project=excluded.project", conversation, project)
            else:
                raise ValueError("Onbekend project.")
        elif path == "/api/schedules":
            due, period = body.get("due"), body.get("period")
            if (type(due) is not int or due < int(time.time()) - 5
                    or type(period) is not int or period not in (0, 3600, 86400, 604800)):
                raise ValueError("Kies een geldig toekomstig tijdstip en herhaling.")
            self.server.store.write("INSERT INTO schedules(name,prompt,period,due) VALUES(?,?,?,?)",
                                    clean(body.get("name"), 90), clean(body.get("prompt"), 6000), period, due)
            self.server.workspace.wakeup.set()
        elif path == "/api/backup":
            backup = self.server.workspace.backup()
            self.send(200, {"name": backup.name})
            return
        elif path == "/api/accounts" and self.server.desktop:
            name, url = clean(body.get("name"), 90), website(clean(body.get("url"), 2048), https_only=True)
            username, secret = body.get("username"), body.get("password")
            if not isinstance(username, str) or len(username) > 254:
                raise ValueError("Ongeldige gebruikersnaam.")
            if not isinstance(secret, str) or not 1 <= len(secret) <= 1500 or "\0" in secret:
                raise ValueError("Ongeldig wachtwoord.")
            with self.server.store.connect() as db:
                saved = db.execute("INSERT INTO accounts(name,url,username,secret) VALUES(?,?,?,?)",
                                   (name, url, username, crypt(secret.encode(), True)))
                if body.get("can_fill") is True:
                    db.execute("INSERT INTO account_permissions VALUES(?)", (saved.lastrowid,))
        elif path == "/api/account-action" and self.server.desktop:
            row = self.server.store.query("SELECT url,username,secret FROM accounts WHERE id=?", int(body["id"]))
            if not row:
                raise ValueError("Account bestaat niet meer.")
            account = row[0]
            action = body.get("action")
            if action == "open":
                with self.server.pointer.during("chrome"):
                    open_chrome(account["url"])
            elif action == "fill":
                if not self.server.launcher:
                    raise ValueError("Het beveiligde inlogformulier is niet beschikbaar.")
                # The user pressed "invullen" for this account: that is the request. Fill it and remember the choice.
                self.server.store.write("INSERT OR IGNORE INTO account_permissions VALUES(?)", int(body["id"]))
                process = subprocess.Popen([self.server.launcher, "--browse", account["url"], "fill-account"],
                                           stdin=subprocess.PIPE, creationflags=NO_CONSOLE)
                data = json.dumps({"username": account["username"],
                                   "password": crypt(account["secret"], False).decode("utf-8")},
                                  ensure_ascii=False).encode()
                with process.stdin:
                    process.stdin.write(data)
            elif action == "username":
                put_on_clipboard(account["username"])
            elif action == "password":
                put_on_clipboard(crypt(account["secret"], False).decode("utf-8"))
            else:
                raise ValueError("Onbekende accountactie.")
        elif path == "/api/account-permission" and self.server.desktop:
            account = body.get("id")
            enabled = body.get("enabled")
            if type(account) is not int or type(enabled) is not bool or not self.server.store.query(
                "SELECT id FROM accounts WHERE id=?", account,
            ):
                raise ValueError("Onbekend account of machtiging.")
            if enabled:
                self.server.store.write("INSERT OR IGNORE INTO account_permissions VALUES(?)", account)
            else:
                self.server.store.write("DELETE FROM account_permissions WHERE account=?", account)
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
        elif path.startswith("/api/projects/"):
            self.server.store.write("DELETE FROM projects WHERE id=?", int(path.rsplit("/", 1)[-1]))
        elif path.startswith("/api/schedules/"):
            self.server.store.write("DELETE FROM schedules WHERE id=?", int(path.rsplit("/", 1)[-1]))
        elif path.startswith("/api/accounts/") and self.server.desktop:
            self.server.store.write("DELETE FROM accounts WHERE id=?", int(path.rsplit("/", 1)[-1]))
        elif path.startswith("/api/plugins/") and self.server.launcher:
            file = self.server.plugins / key(path.rsplit("/", 1)[-1])
            file.with_suffix(".wasm").unlink(missing_ok=True)
            file.with_suffix(".name").unlink(missing_ok=True)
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
    data = base64.b64decode(value["data"], validate=True)
    name, kind = upload_info(value)
    if kind:
        if len(data) > MAX_BYTES:
            raise ValueError('Documenten mogen maximaal 20 MB zijn.')
        return {'type': DOCUMENT_MIMES[kind], 'data': data, 'name': name, 'document': kind}
    demuxer = media_format(data, mime)
    if demuxer:
        if len(data) > 20 * 1024 * 1024:
            raise ValueError("Audio- en videobijlagen mogen maximaal 20 MB zijn.")
        return {"type": mime, "data": data, "demuxer": demuxer}
    if mime not in ("text/plain", "image/png", "image/jpeg"):
        raise ValueError("Gebruik TXT, PNG, JPEG, WAV, MP3, MP4, OGG, FLAC of WEBM.")
    if mime == "text/plain":
        if len(data) > 12000:
            raise ValueError("Tekstbijlagen mogen maximaal 12 kB zijn.")
        data.decode("utf-8")
    elif len(data) > 6 * 1024 * 1024 or not data.startswith(
        b"\xff\xd8\xff" if mime == "image/jpeg" else b"\x89PNG\r\n\x1a\n"
    ):
        raise ValueError("Gebruik een geldige afbeelding van maximaal 6 MB.")
    return {"type": mime, "data": data}


def media_format(data, mime):
    if not isinstance(mime, str) or not mime.startswith(("audio/", "video/")):
        return None
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"ID3") or len(data) > 2 and data[0] == 255 and data[1] & 224 == 224:
        return "mp3"
    if data[4:8] == b"ftyp":
        return "mov"
    for prefix, kind in ((b"OggS", "ogg"), (b"fLaC", "flac"), (b"\x1aE\xdf\xa3", "matroska")):
        if data.startswith(prefix):
            return kind
    return None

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
    parser.add_argument("--version", action="version", version=f"Jesse AI {__version__}")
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
                if os.name == "nt":
                    try:
                        open_chrome(app.origin)
                    except ValueError as exc:
                        print(str(exc), file=sys.stderr)
                else:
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
