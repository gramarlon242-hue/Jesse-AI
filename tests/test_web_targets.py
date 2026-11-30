from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import Mock, patch

from jesse.__main__ import App
from jesse.apps import save_address
from jesse.computer import parse_command
from jesse.engine import open_choice_reply
from jesse.store import Store


class NamedDestinations(TestCase):
    def test_drive_in_everyday_dutch(self):
        for prompt in ("open drive", "kan je even mijn Google-Drive openen?", "breng me naar gdrive",
                       "open drive op google", "wil jij even naar mijn Drive gaan?", "start mijn drive",
                       "open Drive van Google", "open m’n drive in mijn browser"):
            with self.subTest(prompt=prompt), patch("jesse.computer.installed_shortcut") as shortcut:
                self.assertEqual(parse_command(prompt), ("website", "Google Drive", "https://drive.google.com/"))
                shortcut.assert_not_called()

    def test_web_app_disk_or_question(self):
        shortcut = ("shortcut", "Spotify", "Spotify.lnk")
        with patch("jesse.computer.installed_shortcut", return_value=shortcut):
            self.assertEqual(parse_command("open de app Spotify"), shortcut)
            self.assertEqual(parse_command("open Spotify in Chrome")[2], "https://open.spotify.com/")
        with patch("jesse.computer.installed_shortcut", return_value=None):
            self.assertEqual(parse_command("open Google Drive app")[0], "choose_site")
            self.assertEqual(parse_command("open de app Testspeler")[0], "missing_app")
        self.assertEqual(parse_command("open mijn C-schijf"), ("folder", "Schijf C", "C:\\"))
        self.assertEqual(parse_command("open de map Drive")[0], "open_path")
        self.assertEqual(parse_command("open D:")[1], "Schijf D")
        self.assertEqual(parse_command("open one drive")[1], "OneDrive")
        self.assertEqual(parse_command("zoek drive op google")[0], "web_search")
        self.assertIsNone(parse_command("Hoe open ik Drive?"))
        self.assertIsNone(parse_command("open Drive niet"))

    def test_named_choices_and_typos_through_chat(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            app.models.candidates = Mock(side_effect=AssertionError("unexpected inference"))
            with patch("jesse.computer.open_chrome") as browser, patch("jesse.computer.installed_shortcut", return_value=None):
                def say(prompt):
                    chat = "d" * 32
                    task = app.engine.submit(chat, prompt, None, "auto", None)
                    deadline = monotonic() + 4
                    while monotonic() < deadline:
                        row = app.store.query("SELECT state,model,detail FROM tasks WHERE id=?", task)[0]
                        if row["state"] in ("done", "failed"):
                            break
                        sleep(0.01)
                    self.assertEqual(row["state"], "done", row)
                    self.assertIsNone(row["model"])
                    return app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' "
                                           "ORDER BY id DESC LIMIT 1", chat)[0]["text"]
                self.assertIn("Google Drive", say("open drive"))
                self.assertIn("OneDrive", say("nee, ik bedoelde OneDrive"))
                self.assertIn("Outlook", say("open mail"))
                self.assertIn("Gmail", say("ja"))
                self.assertIn("Outlook", say("de tweede"))
                self.assertIn("Google Agenda", say("open mijn agenda"))
                self.assertIn("Google Agenda", say("die van Google"))
                self.assertIn("Google Drive", say("open drvie"))
                self.assertIn("Google Drive", say("ja graag"))
                self.assertIn("Bedoel je", say("open Mijn Studieportaal"))
                self.assertIn("beste", say("ja"))
                say("open https://example.com/AbC")
                say("open google dirve")
                self.assertIn("niets geopend", say("laat maar"))
                save_address(app.store, "appflowy", "https://example.com/eigen")
                self.assertIn("AppFlowy", say("open AppFlowy in Chrome"))
                self.assertEqual([call.args[0] for call in browser.call_args_list], [
                    "https://drive.google.com/", "https://onedrive.live.com/", "https://outlook.live.com/mail/",
                    "https://calendar.google.com/", "https://drive.google.com/",
                    "https://duckduckgo.com/?q=%5CMijn%20Studieportaal", "https://example.com/AbC", "https://example.com/eigen",
                ])
            app.models.candidates.assert_not_called()

    def test_web_opens_use_chrome_regardless_of_default_browser(self):
        with patch("jesse.computer.installed_shortcut") as shortcut:
            for prompt in ("open drive in Edge", "open Firefox en ga naar drive", "open drive in mijn browser"):
                with self.subTest(prompt=prompt):
                    self.assertEqual(parse_command(prompt), ("website", "Google Drive", "https://drive.google.com/"))
            for prompt in ("open mijn browser", "start Firefox", "open Microsoft Edge", "open Google Chrome"):
                with self.subTest(prompt=prompt):
                    self.assertEqual(parse_command(prompt), ("website", "Google", "https://www.google.com/"))
            shortcut.assert_not_called()
        with patch("jesse.computer.installed_shortcut", return_value=None):
            self.assertEqual(parse_command("open Cinema Noord"), ("lookup", "Cinema Noord", None))
        self.assertEqual(parse_command("open AppFlowy")[0], "app_web")
        self.assertEqual(parse_command("open de app AppFlowy")[0], "app")

    def test_questions_are_scoped_to_chat_and_submission_order(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            store.submit("q", "a", "open drvie", None)
            store.event("q", "open-question", {"target": "drvie", "options": ["Google Drive"]})
            store.finish("q", "a", "Bedoel je Google Drive?", None)
            store.submit("reply", "a", "ja", None)
            store.submit("other", "b", "ja", None)
            store.submit("later", "a", "ja", None)
            self.assertIsNone(open_choice_reply(store, "b", "other", "ja"))
            self.assertIsNone(open_choice_reply(store, "a", "later", "ja"))
            self.assertEqual(open_choice_reply(store, "a", "reply", "ja")[1], "Google Drive")
