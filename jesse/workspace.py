"""Durable local schedules and consistent database snapshots."""

import logging
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


BACKUP = re.compile(r"jesse-(\d{8}T\d{6})-([0-9a-f]{8})\.zip")


class Workspace:
    def __init__(self, store, engine, data):
        self.store = store
        self.engine = engine
        self.path = data / "backups"
        self.path.mkdir(exist_ok=True)
        self.stopped = threading.Event()
        self.backup_lock = threading.Lock()
        self.wakeup = threading.Event()
        self.worker = threading.Thread(target=self.run, daemon=True, name="jesse-schedules")
        self.worker.start()

    def close(self):
        self.stopped.set()
        self.wakeup.set()
        self.worker.join(timeout=2)

    def run(self):
        while not self.stopped.is_set():
            try:
                instant = int(time.time())
                for row in self.store.query("SELECT * FROM schedules WHERE enabled=1 AND due<=? ORDER BY due LIMIT 10",
                                            instant):
                    period = row["period"]
                    if not self.engine.models.managed or self.engine.models.managed.connection():
                        next_due = row["due"] + ((instant - row["due"]) // period + 1) * period if period else None
                        self.engine.submit(uuid.uuid4().hex, row["prompt"], None, "auto", None,
                                           schedule=(row["id"], row["due"], next_due))
                backups = self.backups()
                if not backups or instant - backups[0]["created"] >= 86400:
                    self.backup()
            except Exception:
                logging.exception("Local schedule or backup failed")
            self.wakeup.wait(10)
            self.wakeup.clear()

    def backups(self):
        files = [path for path in self.path.iterdir() if path.is_file() and BACKUP.fullmatch(path.name)]
        files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        return [{"name": path.name, "created": path.stat().st_mtime, "size": path.stat().st_size} for path in files]

    def backup(self):
        with self.backup_lock, TemporaryDirectory(dir=self.path) as temporary:
            scratch = self.path / temporary
            database = scratch / "jesse.sqlite3"
            snapshot = sqlite3.connect(database)
            try:
                with self.store.connect() as source:
                    source.backup(snapshot)
                artifacts = snapshot.execute("SELECT artifact FROM tasks WHERE artifact IS NOT NULL UNION "
                                             "SELECT artifact FROM messages WHERE artifact IS NOT NULL").fetchall()
            finally:
                snapshot.close()
            destination = scratch / "snapshot.zip"
            with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
                archive.write(database, "jesse.sqlite3")
                for (name,) in artifacts:
                    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{2,5}", name):
                        continue
                    path = self.engine.folder / name
                    try:
                        archive.write(path, "artifacts/" + name)
                    except FileNotFoundError:
                        pass
                for path in (self.path.parent / "plugins").glob("*"):
                    if path.is_file() and re.fullmatch(r"[0-9a-f]{32}\.(wasm|name)", path.name):
                        try:
                            archive.write(path, "plugins/" + path.name)
                        except FileNotFoundError:
                            pass
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            target = self.path / f"jesse-{stamp}-{uuid.uuid4().hex[:8]}.zip"
            destination.replace(target)
            for old in self.backups()[7:]:
                (self.path / old["name"]).unlink(missing_ok=True)
            return target
