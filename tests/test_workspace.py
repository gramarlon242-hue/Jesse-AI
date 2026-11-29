from pathlib import Path
import json
import sqlite3
import tempfile
import time
import unittest
from urllib.request import Request, urlopen
from zipfile import ZipFile
from threading import Thread
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jesse.__main__ import App
from jesse.browser import read_page
from jesse.documents import write_document
from jesse.store import Store


class OfficeFormats(unittest.TestCase):
    def test_documents(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_document(root / "result.pdf", "Jesse tekst " + "met uitleg\n" * 90)
            self.assertGreaterEqual((root / "result.pdf").read_bytes().count(b"/Type /Page "), 2)
            write_document(root / "result.docx", "Nederlands & tekst")
            with ZipFile(root / "result.docx") as archive:
                self.assertIn(b"Nederlands &amp; tekst", archive.read("word/document.xml"))
            write_document(root / "result.xlsx", "Naam,Aantal\nTest,3\nOnveilig,=A1")
            with ZipFile(root / "result.xlsx") as archive:
                sheet = archive.read("xl/worksheets/sheet1.xml")
                self.assertIn(b"=A1", sheet)
                self.assertNotIn(b"<f>", sheet)


class ApplicationData(unittest.TestCase):
    def test_projects_and_downloadable_backup(self):
        with tempfile.TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            thread = Thread(target=app.serve_forever, daemon=True)
            thread.start()

            def call(path, body=None):
                request = Request(app.origin + path, headers={
                    "X-Jesse-Token": app.token, "Content-Type": "application/json",
                }, data=json.dumps(body).encode() if body is not None else None)
                with urlopen(request, timeout=8) as response:
                    return response.read()

            try:
                call("/api/projects", {"name": "Testproject"})
                project = json.loads(call("/api/session"))["projects"][0]["id"]
                request = {"conversation": "b" * 32, "prompt": "Document uit dit project",
                           "tool": "documents", "project": project, "format": "pdf"}
                activity = json.loads(call("/api/tasks", request))["id"]
                for _ in range(50):
                    task = json.loads(call("/api/activity?id=" + activity))["task"]
                    if task["state"] == "done":
                        break
                    time.sleep(.05)
                else:
                    self.fail(task)
                self.assertTrue(call("/api/file/" + task["artifact"]).startswith(b"%PDF"))
                self.assertEqual(json.loads(call("/api/session"))["conversations"][0]["project"], project)
                saved = json.loads(call("/api/backup", {}))["name"]
                target = Path(folder) / "backup-test.zip"
                target.write_bytes(call("/api/backups/" + saved))
                with ZipFile(target) as archive:
                    archive.extract("jesse.sqlite3", Path(folder) / "copied")
                    self.assertIn("artifacts/" + task["artifact"], archive.namelist())
                with sqlite3.connect(Path(folder) / "copied" / "jesse.sqlite3") as db:
                    self.assertEqual(db.execute("SELECT name FROM projects").fetchone()[0], "Testproject")
            finally:
                app.shutdown()
                thread.join()

    def test_scheduler_claim_and_restart_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "jesse.sqlite3"
            store = Store(database)
            schedule = store.write("INSERT INTO schedules(name,prompt,period,due) VALUES('test','test',3600,10)")
            first = ("a" * 32, "b" * 32, "test", None)
            self.assertTrue(store.submit(*first, schedule=(schedule, 10, 3610)))
            self.assertFalse(store.submit("c" * 32, "d" * 32, "test", None, schedule=(schedule, 10, 3610)))
            store.status(first[0], "running")
            store.event(first[0], "delta", "deel van onafgemaakt antwoord")
            restarted = Store(database)
            self.assertEqual(restarted.query("SELECT state FROM tasks")[0]["state"], "queued")
            self.assertEqual(restarted.query("SELECT * FROM events WHERE task=?", first[0]), [])
            self.assertEqual(restarted.query("SELECT due FROM schedules")[0]["due"], 3610)


class ReadBrowser(unittest.TestCase):
    def test_reader_and_private_addresses(self):
        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b'<title>Testsite</title><p>Publieke tekst</p><script>ignored()</script>'
                                 b'<a href="/next">Volgende</a><a href="javascript:ignored()">Afwijzen</a>')

            def log_message(self, *_):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
            thread = Thread(target=site.serve_forever, daemon=True)
            thread.start()
            try:
                with self.assertRaisesRegex(ValueError, "publieke"):
                    read_page("http://127.0.0.1")
                import socket
                original = socket.getaddrinfo
                with patch("jesse.browser.socket.getaddrinfo", wraps=original) as resolve:
                    resolve.side_effect = lambda host, *args, **kwargs: original("93.184.216.34" if host == "example.com" else host, *args, **kwargs)
                    with patch("jesse.browser.connect_public", side_effect=lambda *_: socket.create_connection(
                            ("127.0.0.1", site.server_port), timeout=2)):
                        parsed = read_page("http://example.com")
                self.assertEqual(parsed["title"], "Testsite")
                self.assertIn("Publieke tekst", parsed["text"])
                self.assertNotIn("ignored()", parsed["text"])
                self.assertEqual(parsed["links"], [{"label": "Volgende", "url": "http://example.com/next"}])
            finally:
                site.shutdown()
                thread.join()
