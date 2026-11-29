"""Search saved notes using local Qwen embeddings cached per revision."""

import hashlib
import json
import math
import os
import secrets
import socket
import subprocess
import time
from contextlib import contextmanager

from .desktop_setup import stop_process
from .providers import NO_CONSOLE, read_json
from .resources import EMBEDDING


@contextmanager
def endpoint(resources):
    if not resources.ready("memory"):
        raise ValueError("Installeer het semantische zoekmodel bij Modellen.")
    with socket.socket() as socket_address:
        socket_address.bind(("127.0.0.1", 0))
        port = socket_address.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    key = secrets.token_urlsafe(32)
    headers = {"Authorization": "Bearer " + key}
    with subprocess.Popen([
        resources.executable("memory"), "--model", str(resources.model("memory")),
        "--host", "127.0.0.1", "--port", str(port), "--api-key", key,
        "--embedding", "--pooling", "last", "--ctx-size", "2048", "--parallel", "1",
        "--threads", "4", "--n-gpu-layers", "0", "--no-webui",
    ], env={k: v for k, v in os.environ.items() if not k.upper().startswith("LLAMA_")},
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=NO_CONSOLE) as process:
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if read_json(url, "/v1/models", timeout=1, headers=headers)["data"]:
                        break
                except (OSError, ValueError, KeyError):
                    time.sleep(0.3)
            else:
                raise ValueError("Het lokale zoekmodel kon niet worden gestart.")
            yield url, headers
        finally:
            stop_process(process)


def notes_search(store, resources, query):
    notes = store.query("""SELECT n.id,n.text,v.digest,v.vector FROM notes n
                           LEFT JOIN note_vectors v ON n.id=v.note ORDER BY updated DESC LIMIT 150""")
    if not notes:
        return []
    with endpoint(resources) as (url, headers):
        def embed(text):
            return read_json(url, "/v1/embeddings", {"input": text}, timeout=30,
                             headers=headers)["data"][0]["embedding"]

        top = embed("Instruct: Find saved notes relevant to the search.\nQuery: " + query)
        ranked = []
        for row in notes:
            document = row["text"][:1400]
            digest = hashlib.sha256((EMBEDDING.digest + document).encode()).hexdigest()
            vector = json.loads(row["vector"]) if row["digest"] == digest and row["vector"] else None
            if vector is None:
                vector = embed(document)
                store.write("INSERT OR REPLACE INTO note_vectors VALUES(?,?,?)", row["id"], digest, json.dumps(vector))
            norm = math.sqrt(sum(x*x for x in top) * sum(y*y for y in vector))
            score = sum(x*y for x, y in zip(top, vector)) / norm if norm else 0
            ranked.append((score, {"id": row["id"], "text": row["text"]}))
    return [row for _, row in sorted(ranked, key=lambda item: item[0], reverse=True)[:8]]
