import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS conversations(
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages(
                    id INTEGER PRIMARY KEY, conversation TEXT NOT NULL
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL, text TEXT NOT NULL, artifact TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks(
                    id TEXT PRIMARY KEY, conversation TEXT NOT NULL
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    prompt TEXT NOT NULL, tool TEXT, state TEXT NOT NULL,
                    model TEXT, detail TEXT, artifact TEXT,
                    created TEXT NOT NULL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events(
                    id INTEGER PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes(
                    id INTEGER PRIMARY KEY, text TEXT NOT NULL, updated TEXT NOT NULL
                );
            """)
            db.execute(
                "UPDATE tasks SET state='interrupted', detail=?, updated=? "
                "WHERE state IN ('queued','running','paused','stopping')",
                ("De app is herstart. Dien de opdracht opnieuw in.", now()),
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=8)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def query(self, sql, *args):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def write(self, sql, *args):
        with self.connect() as db:
            return db.execute(sql, args).lastrowid

    def event(self, task, kind, value):
        self.write("INSERT INTO events(task, kind, value) VALUES(?,?,?)",
                   task, kind, json.dumps(value, ensure_ascii=False))

    def status(self, task, state, detail=None):
        self.write("UPDATE tasks SET state=?,detail=?,updated=? WHERE id=?", state, detail, now(), task)

    def submit(self, task, conversation, prompt, tool):
        stamp = now()
        with self.connect() as db:
            db.execute(
                "INSERT INTO conversations VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated",
                (conversation, prompt.splitlines()[0][:65], stamp),
            )
            db.execute("INSERT INTO messages(conversation,role,text) VALUES(?,'user',?)",
                       (conversation, prompt))
            db.execute(
                "INSERT INTO tasks(id,conversation,prompt,tool,state,created,updated) VALUES(?,?,?,?,'queued',?,?)",
                (task, conversation, prompt, tool, stamp, stamp),
            )

    def finish(self, task, conversation, text, artifact):
        with self.connect() as db:
            db.execute("INSERT INTO messages(conversation,role,text,artifact) VALUES(?,'assistant',?,?)",
                       (conversation, text, artifact))
            db.execute("UPDATE tasks SET state='done', detail=NULL, artifact=?, updated=? WHERE id=?",
                       (artifact, now(), task))

    def delete(self, conversation):
        with self.connect() as db:
            artifacts = [row[0] for row in db.execute(
                "SELECT artifact FROM tasks WHERE conversation=? AND artifact IS NOT NULL", (conversation,),
            )]
            db.execute("DELETE FROM conversations WHERE id=?", (conversation,))
        return artifacts
