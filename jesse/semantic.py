"""Local E5 passage retrieval over notes, conversation history and extracted documents."""
import hashlib
import json
import threading
import re
import math
from collections import Counter, OrderedDict
import os
import sqlite3
import sys
from contextlib import contextmanager

from .resources import E5, E5_LIB, TOKENIZER


def chunks(text):
    # Overlap preserves a sentence or identifier that straddles a boundary.
    for offset in range(0, len(text), 1050):
        excerpt = text[offset:offset + 1200].strip()
        if excerpt:
            yield excerpt
        if offset + 1200 >= len(text):
            break


def passages(store, conversation=None, chat=False):
    for row in store.query("SELECT id,text FROM notes ORDER BY updated DESC LIMIT ?", 80 if chat else 500):
        for excerpt in chunks(row["text"]):
            yield "note", row["id"], "Notitie", excerpt
    where = "WHERE m.conversation=?" if conversation else ""
    rows = store.query(f"""SELECT m.id,m.text,c.title,d.name,d.content FROM messages m
                         JOIN conversations c ON c.id=m.conversation
                         LEFT JOIN document_inputs d ON d.artifact=m.artifact {where}
                         ORDER BY m.id DESC LIMIT ? OFFSET ?""",
                       *((conversation,) if conversation else ()), 32 if chat else 100, 1 if chat else 0)
    for row in rows:
        for excerpt in chunks(row["text"]):
            yield "message", row["id"], row["title"], excerpt
        if row["content"]:
            for section in json.loads(row["content"]).get("sections", []):
                for excerpt in chunks(section["text"]):
                    yield "message", row["id"], row["name"] + " · " + section["label"], excerpt


def ranked_passages(rows, query):
    # Rare words help names, invoice numbers and filenames survive the embedding budget.
    token = r"[\w]+(?:[-.][\w]+)*"
    words = set(re.findall(token, query.casefold())) - set("de het een en van voor op in is wat hoe mijn ik je met".split())
    hits = [words.intersection(re.findall(token, (source + " " + text).casefold())) for _, _, source, text in rows]
    counts = Counter(word for hit in hits for word in hit)
    weights = {word: math.log1p(len(rows) / (1 + counts[word])) for word in words}
    total = sum(weights.values()) or 1
    ranked = [(sum(weights[w] for w in hit) / total, row) for row, hit in zip(rows, hits)]
    return sorted(ranked, key=lambda item: -item[0])


class SemanticMemory:
    def __init__(self, store, resources):
        self.store = store
        self.resources = resources
        self.lock = threading.Lock()
        self.session = None
        self.tokenizer = None
        self.queries = OrderedDict()

    def close(self):
        with self.lock:
            self.session = self.tokenizer = None
            self.queries.clear()

    def embed(self, text):
        import sqlite_vec
        folder = self.resources.folder / "e5"
        if os.name == "nt" and str(folder / E5_LIB) not in sys.path:
            sys.path.append(str(folder / E5_LIB))
        try:
            import numpy as np
            import onnxruntime as ort
            import sentencepiece
        except ImportError as exc:
            raise ValueError("De E5-engine ontbreekt. Installeer het geheugenpakket bij Modellen.") from exc
        if self.session is None:
            ort.disable_telemetry_events()
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self.tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / TOKENIZER.filename))
            self.session = ort.InferenceSession(str(folder / E5.filename), options, providers=["CPUExecutionProvider"])
        # XLM-R reserves IDs 0/1/2/3 for BOS/pad/EOS/unknown. SentencePiece's
        # vocabulary is offset by one in the original multilingual E5 tokenizer.
        pieces = self.tokenizer.encode(text)[:510]
        ids = np.array([[0, *(p + 1 if p != 0 else 3 for p in pieces), 2]], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        hidden = self.session.run(None, {v.name: inputs[v.name] for v in self.session.get_inputs()})[0]
        vector = hidden[0].mean(axis=0)
        if vector.shape != (384,):
            raise ValueError("Het zoekmodel gaf een onverwachte vectorgrootte.")
        return sqlite_vec.serialize_float32(vector.tolist())

    @contextmanager
    def access(self, chat):
        acquired = self.lock.acquire(blocking=not chat)
        try:
            yield acquired
        finally:
            if acquired:
                self.lock.release()

    def search(self, query, conversation=None, chat=False):
        if not self.resources.ready("e5"):
            raise ValueError("Download E5 bij Modellen.")
        try:
            import sqlite_vec
        except ImportError as exc:
            raise ValueError("Installeer sqlite-vec voor inhoudelijk zoeken.") from exc
        with self.access(chat) as acquired, self.store.connect() as db:
            if not acquired:
                return []
            db.isolation_level = None
            db.enable_load_extension(True)
            try:
                sqlite_vec.load(db)
            finally:
                db.enable_load_extension(False)
            db.execute("CREATE TEMP TABLE candidates(text PRIMARY KEY,source,vector BLOB, lexical REAL, preference REAL)")
            rows = list(passages(self.store, conversation, chat))
            if not rows:
                return []
            budget = 3 if chat else 48
            seen = set()
            for lexical, (kind, owner, source, text) in ranked_passages(rows, query):
                if text in seen:
                    continue
                digest = hashlib.sha256((E5.digest + text).encode()).hexdigest()
                # Both owner columns reference live source rows with cascading deletion.
                cached = db.execute(f"SELECT vector FROM semantic_vectors WHERE {kind}=? AND digest=?",
                                    (owner, digest)).fetchone()
                if not cached and budget <= 0:
                    continue
                if cached:
                    vector = cached[0]
                else:
                    budget -= 1
                    vector = self.embed("passage: " + text)
                    try:
                        db.execute(f"INSERT INTO semantic_vectors({kind},digest,vector) VALUES(?,?,?) "
                                   "ON CONFLICT DO NOTHING", (owner, digest, vector))
                    except sqlite3.IntegrityError:
                        # The source was removed while this passage was being embedded.
                        continue

                seen.add(text)
                # When meaning is close, prefer an explicitly saved note over conversational filler.
                db.execute("INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?)",
                           (text, source, vector, lexical, 0.015 if kind == "note" else 0))
            if not db.execute("SELECT 1 FROM candidates LIMIT 1").fetchone():
                return []
            key = query[:500]
            if key not in self.queries:
                self.queries[key] = self.embed("query: " + key)
                if len(self.queries) > 16:
                    self.queries.popitem(last=False)
            self.queries.move_to_end(key)
            needle = self.queries[key]
            return [dict(row) for row in db.execute(
                "SELECT text,source,distance,distance - 0.12 * lexical - preference AS score FROM "
                "(SELECT *, vec_distance_cosine(vector,?) AS distance FROM candidates) ORDER BY score, distance LIMIT ?", (needle, 3 if chat else 8))]
