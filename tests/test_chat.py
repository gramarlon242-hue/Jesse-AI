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


class ContextAndArithmetic(unittest.TestCase):
    def test_explicit_calculations_do_not_require_a_language_model(self):
        from jesse.calculator import calculate

        self.assertEqual(calculate("hoeveel is 44564 x 489465 x4984654"),
                         "De uitkomst is 108.727.856.394.782.040.")
        self.assertEqual(calculate("bereken 3,5 × (2+4)"), "De uitkomst is 21.")
        self.assertEqual(calculate("1/3"), "De exacte uitkomst is 1/3.")
        self.assertEqual(calculate("1/0"), "Delen door nul is niet gedefinieerd.")
        self.assertIsNone(calculate("wat is x"))

    def test_browser_and_recalculation_use_the_same_conversation(self):
        from jesse.engine import conversation_calculation, recent_browser_destination

        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            browser, math = "b" * 32, "c" * 32
            app.store.submit("1" * 32, browser, "open roblox", "computer")
            app.store.finish("1" * 32, browser, "Windows heeft Roblox geopend.", None)
            self.assertEqual(recent_browser_destination(app.store, browser), ("Roblox", "https://www.roblox.com/"))
            self.assertIsNone(recent_browser_destination(app.store, math))
            app.store.submit("2" * 32, math, "hoeveel is 44564 x 489465 x4984654", None)
            app.store.finish("2" * 32, math, "9999999999", None)
            app.store.submit("3" * 32, math, "niet juist", None)
            app.store.finish("3" * 32, math, "9999999999", None)
            self.assertEqual(conversation_calculation(app.store, math, "echt?"),
                             "Ik heb het nagerekend. De uitkomst is 108.727.856.394.782.040.")
            self.assertIsNone(conversation_calculation(app.store, browser, "echt?"))
