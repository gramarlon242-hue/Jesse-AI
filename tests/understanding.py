"""Run the understanding exam through Jesse's real engine without touching the pc.

python -m tests.understanding            # rules only (no language model)
python -m tests.understanding --llama http://127.0.0.1:18090 --key KEY   # with a real local model
"""
import argparse
import re
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from jesse.__main__ import App
from jesse.engine import Engine
from tests.understanding_cases import CASES


def words(text):
    return re.findall(r"\w+", text.casefold())


def outcome(action, tool):
    """Normalise what the engine decided into the exam's vocabulary."""
    if tool:
        return ("tool", tool)
    if not action:
        return "chat"
    kind, label, value = action
    if kind in ("website", "compose"):
        return ("open", value)
    if kind in ("lookup", "lucky"):
        return ("lookup", label.casefold())
    if kind == "mail_task":
        return ("mail", label)
    if kind == "youtube_play":
        return ("play", label.casefold()) if value == "top" else ("play", label.casefold(), "newest")
    if kind == "youtube_search":
        return ("youtube", label.casefold())
    if kind == "web_search":
        return ("google", label.casefold())
    if kind in ("program", "folder"):
        return (kind, label)
    if kind in ("choose_site", "unknown_target", "missing_app", "ask"):
        return ("ask",)
    if kind in ("recycle", 'read_file'):
        return (kind, value.casefold())
    if kind in ("help", "capture", "shutdown", "windows", "agent"):
        return (kind,)
    return (kind, label)


def matches(got, expected):
    if isinstance(expected, list):
        return any(matches(got, option) for option in expected)
    if got == expected:
        return True
    if isinstance(got, tuple) and isinstance(expected, tuple) and got[0] == expected[0] and got[0] in (
            "youtube", "google", "lookup", "play"):
        want, have = words(expected[1]), words(got[1])
        return set(want) <= set(have) and len(have) <= len(want) + 2 and got[2:] == expected[2:]
    return False


class Exam:
    def __init__(self, llama=None, key=None):
        self.stack = ExitStack()
        folder = self.stack.enter_context(TemporaryDirectory())
        self.app = self.stack.enter_context(App(0, Path(folder), None))
        self.app.engine.computer = True
        self.app.engine.facts = lambda prompt: None
        self.decided = None
        if llama:
            class Setup:
                def status(self):
                    return {"state": "done", "detail": "", "device": "CPU", "model": "Qwen3.5-4B"}

                def connection(self):
                    return (llama, {"Authorization": "Bearer " + key}, None, None)

                def install(self):
                    pass
            self.app.models.managed = Setup()
            model = {"name": "Qwen3.5-4B", "source": "Jesse lokaal", "vision": False, "size": 1}
            self.app.models.candidates = lambda mode, vision=False: [model]
        exam = self

        def perform(action, target, *, check=lambda: None):
            exam.decided = ("action", action)
            exam.actions.append(outcome(action, None))
            return "ok", None

        def open_app(store, value, pointer=None):
            exam.decided = ("action", ("app", value, value))
            exam.actions.append(("app", value))

        def execute(tool, *args, **kwargs):
            exam.decided = ("tool", tool)
            raise RuntimeError("exam")

        def mail_task(engine, job, event, text):
            from jesse.mail_task import mail_request
            request = mail_request(text) or {}
            exam.decided = ("action", ("mail_task", "versturen" if request.get("send") else "klaarzetten", None))
            return "ok"

        def agent(goal, decide, open_target, check, event, **options):
            exam.decided = ("action", ("agent", goal, None))  # after any opening step Jesse did first
            return "ok"

        def read_document(engine, job, value, event):
            exam.decided = ('action', ('read_file', 'Document lezen', value))
            raise RuntimeError('exam')  # Observe the request, never read an actual file during the exam.

        original = Engine.infer

        def infer(engine, job, candidates, messages, *, structured=False, publish=True, think=False, max_tokens=None):
            if not structured:
                return "CHAT"  # the exam only checks decisions, not the wording of chat answers
            return original(engine, job, candidates, messages, structured=structured, publish=publish, think=think, max_tokens=max_tokens)

        for target, replacement in (("jesse.engine.run_agent", agent), ("jesse.engine.Engine.mail_task", mail_task), ("jesse.engine.pause", lambda seconds: None), ("jesse.mail_task.pause", lambda seconds: None), ("jesse.engine.perform", perform), ("jesse.engine.open_app", open_app),
                                    ('jesse.engine.Engine.read_local_document', read_document),
                                    ("jesse.engine.execute", execute), ("jesse.engine.Engine.infer", infer),
                                    ("jesse.engine.resolve", lambda store, name, ask=None: ("lookup", name, None)),
                                    ("jesse.engine.play_video", lambda action: action),
                                    ("jesse.computer.installed_shortcut", lambda *a, **k: None)):
            self.stack.enter_context(patch(target, replacement))

    def ask(self, prompt, conversation=None):
        self.decided = None
        self.actions = []
        conversation = conversation or ("x" * 31 + str(time.monotonic_ns() % 10))
        task = self.app.engine.submit(conversation, prompt, None, "auto", None)
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            row = self.app.store.query("SELECT state FROM tasks WHERE id=?", task)[0]
            if row["state"] in ("done", "failed", "stopped"):
                break
            time.sleep(0.01)
        if len(self.actions) > 1:
            return ("steps", tuple(self.actions))
        kind, value = self.decided or (None, None)
        return outcome(value if kind == "action" else None, value if kind == "tool" else None)

    def close(self):
        self.stack.close()


def run(llama=None, key=None, cases=CASES, show=True):
    if not llama:  # writing an image prompt or a document needs the language model
        cases = [case for case in cases if case[1] not in (("tool", "images"), ("tool", "documents"))]
    exam = Exam(llama, key)
    failures = []
    try:
        for index, (prompt, expected) in enumerate(cases):
            got = exam.ask(prompt, conversation=f"{index:032d}")
            if not matches(got, expected):
                failures.append((prompt, expected, got))
                if show:
                    print(f"FOUT  {prompt!r}\n      verwacht {expected}\n      kreeg    {got}", flush=True)
    finally:
        exam.close()
    if show:
        print(f"\n{len(cases) - len(failures)}/{len(cases)} goed")
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--llama")
    parser.add_argument("--key", default="")
    args = parser.parse_args()
    sys.exit(1 if run(args.llama, args.key) else 0)
