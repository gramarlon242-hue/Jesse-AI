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
                CREATE INDEX IF NOT EXISTS tasks_by_conversation ON tasks(conversation);
                CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages(conversation,id);
                CREATE INDEX IF NOT EXISTS events_by_task_kind ON events(task,kind);
                CREATE TABLE IF NOT EXISTS document_inputs(
                    artifact TEXT PRIMARY KEY, name TEXT NOT NULL, content TEXT
                );
                CREATE TABLE IF NOT EXISTS notes(
                    id INTEGER PRIMARY KEY, text TEXT NOT NULL, updated TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_chats(
                    conversation TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
                    project INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS schedules(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, prompt TEXT NOT NULL,
                    period INTEGER NOT NULL, due INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS scheduled_runs(
                    task TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
                    schedule INTEGER REFERENCES schedules(id) ON DELETE SET NULL
                );
                CREATE TABLE IF NOT EXISTS accounts(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL,
                    username TEXT NOT NULL, secret BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_permissions(
                    account INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS note_vectors(
                    note INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
                    digest TEXT NOT NULL, vector TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS semantic_vectors(
                    note INTEGER REFERENCES notes(id) ON DELETE CASCADE,
                    message INTEGER REFERENCES messages(id) ON DELETE CASCADE,
                    digest TEXT NOT NULL, vector BLOB NOT NULL,
                    UNIQUE(note,digest), UNIQUE(message,digest)
                );
                CREATE TRIGGER IF NOT EXISTS invalidate_note_vectors AFTER UPDATE OF text ON notes
                BEGIN DELETE FROM semantic_vectors WHERE note=NEW.id; END;
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            """)
            db.execute("DELETE FROM events WHERE task IN (SELECT t.id FROM tasks t "
                       "JOIN scheduled_runs r ON t.id=r.task WHERE t.state='running')")
            db.execute("UPDATE tasks SET state='queued',detail=NULL WHERE state='running' "
                       "AND id IN (SELECT task FROM scheduled_runs)")
            db.execute(
                "UPDATE tasks SET state='interrupted', detail=?, updated=? "
                "WHERE state IN ('queued','running','paused','stopping') "
                "AND (state!='queued' OR id NOT IN (SELECT task FROM scheduled_runs))",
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

    def submit(self, task, conversation, prompt, tool, *, project=None, schedule=None, image=None, document_name=None):
        stamp = now()
        with self.connect() as db:
            if schedule:
                schedule_id, old_due, next_due = schedule
                result = db.execute("UPDATE schedules SET due=?, enabled=? WHERE id=? AND enabled=1 AND due=?",
                                    (next_due or old_due, int(next_due is not None), schedule_id, old_due))
                if not result.rowcount:
                    return False
            db.execute(
                "INSERT INTO conversations VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated",
                (conversation, prompt.splitlines()[0][:65], stamp),
            )
            db.execute("INSERT INTO messages(conversation,role,text,artifact) VALUES(?,'user',?,?)",
                       (conversation, prompt, image))
            if document_name:
                db.execute('INSERT INTO document_inputs(artifact,name) VALUES(?,?)', (image, document_name))
            db.execute(
                "INSERT INTO tasks(id,conversation,prompt,tool,state,created,updated) VALUES(?,?,?,?,'queued',?,?)",
                (task, conversation, prompt, tool, stamp, stamp),
            )
            if project is not None:
                db.execute("INSERT INTO project_chats VALUES(?,?) ON CONFLICT(conversation) "
                           "DO UPDATE SET project=excluded.project", (conversation, project))
            if schedule:
                db.execute("INSERT INTO scheduled_runs VALUES(?,?)", (task, schedule_id))
            return True

    def finish(self, task, conversation, text, artifact):
        with self.connect() as db:
            db.execute("INSERT INTO messages(conversation,role,text,artifact) VALUES(?,'assistant',?,?)",
                       (conversation, text, artifact))
            db.execute("UPDATE tasks SET state='done', detail=NULL, artifact=?, updated=? WHERE id=?",
                       (artifact, now(), task))

    def delete(self, conversation):
        with self.connect() as db:
            artifacts = [row[0] for row in db.execute(
                "SELECT artifact FROM tasks WHERE conversation=? AND artifact IS NOT NULL UNION "
                "SELECT artifact FROM messages WHERE conversation=? AND artifact IS NOT NULL", (conversation, conversation),
            )]
            db.executemany('DELETE FROM document_inputs WHERE artifact=?', ((name,) for name in artifacts))
            db.execute("DELETE FROM conversations WHERE id=?", (conversation,))
        return artifacts
