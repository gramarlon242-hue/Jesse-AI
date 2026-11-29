from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request, urlopen
import json
import time
import unittest

from jesse.__main__ import App


class ChatFollowups(unittest.TestCase):
    def test_screenshot_sequence_gets_clarification_without_a_model(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            conversation = "c" * 32
            for char, question, answer in [
                ("a", "Open chatwood", "Sorry, but I can't help with that."),
                ("b", "hallo", "Hallo! Hoe kan ik u helpen?"),
            ]:
                app.store.submit(char * 32, conversation, question, None)
                app.store.finish(char * 32, conversation, answer, None)
            thread = Thread(target=app.serve_forever, daemon=True)
            thread.start()

            def call(path, body=None):
                request = Request(app.origin + path, headers={
                    "X-Jesse-Token": app.token, "Content-Type": "application/json",
                }, data=json.dumps(body).encode() if body is not None else None)
                with urlopen(request, timeout=2) as response:
                    return json.load(response)

            try:
                for prompt in ("waarom", "?"):
                    job = call("/api/tasks", {"conversation": conversation, "prompt": prompt})["id"]
                    for _ in range(50):
                        task = call("/api/activity?id=" + job)["task"]
                        if task["state"] == "done":
                            break
                        time.sleep(0.03)
                    self.assertEqual(task["state"], "done")
                    self.assertIsNone(task["model"])
                    history = call("/api/history?id=" + conversation)
                    self.assertEqual(history[-1]["text"], "Waar wil je meer over weten?")
                    self.assertIn("Sorry, but I can't help with that.", [message["text"] for message in history])
            finally:
                app.shutdown()
                thread.join()
