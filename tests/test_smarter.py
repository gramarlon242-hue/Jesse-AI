import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import Mock, patch

from jesse.__main__ import App
from jesse.computer import parse_command
from jesse.engine import indirect_desktop_request, planned_desktop_action
from jesse.phrases import LINES, say
from jesse.resolve import proposal, resolve, safe_url
from jesse.store import Store


class UnderstandsEverydayRequests(TestCase):
    def test_creators_and_popular_sites_open_directly(self):
        channel = ("website", "MrBeast op YouTube", "https://www.youtube.com/@MrBeast")
        with patch("jesse.computer.installed_shortcut", return_value=None):
            for prompt in ("open mrbeast", "open Mr Beast", "kun je mrbeast openen?", "ik wil mrbeast kijken",
                           "start mrbeast", "zet mrbeast op youtube", "ga naar mrbeast"):
                with self.subTest(prompt=prompt):
                    self.assertEqual(parse_command(prompt), channel)
            self.assertEqual(parse_command("zet netflix aan")[1], "Netflix")
            self.assertEqual(parse_command("laat me tiktok zien")[1], "TikTok")
            self.assertEqual(parse_command("open twitter")[2], "https://x.com/")

    def test_youtube_searches(self):
        for prompt in ("zoek katten op youtube", "speel katten op YouTube", "open youtube en zoek katten",
                       "zoek op youtube naar katten"):
            with self.subTest(prompt=prompt):
                self.assertEqual(parse_command(prompt),
                                 ("youtube_search", "katten", "https://www.youtube.com/results?search_query=katten"))

    def test_unknown_names_are_looked_up_and_chat_stays_chat(self):
        with patch("jesse.computer.installed_shortcut", return_value=None):
            self.assertEqual(parse_command("open brawl stars"), ("lookup", "brawl stars", None))
        for prompt in ("speel wat muziek", "zet een wekker op", "hoe open ik netflix?", "zet netflix niet aan"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(parse_command(prompt))
        self.assertEqual(parse_command("zet mijn pc uit")[0], "shutdown")

    def test_loose_phrasing_is_sent_to_the_planner(self):
        for prompt in ("kan je even mrbeast voor me opzoeken", "ik heb zin in een potje fortnite",
                       "draai de nieuwste van Drake"):
            self.assertTrue(indirect_desktop_request(prompt), prompt)
        for prompt in ("wat is minecraft?", "hoe open ik youtube", "vertel een mop"):
            self.assertFalse(indirect_desktop_request(prompt), prompt)

    def test_planner_cannot_invent_targets(self):
        prompt = "draai de nieuwste van Drake"
        self.assertEqual(planned_desktop_action(prompt, '{"action":"youtube","target":"Drake"}')[0], "youtube_search")
        self.assertIsNone(planned_desktop_action(prompt, '{"action":"open","target":"Spotify"}'))
        with patch("jesse.computer.installed_shortcut", return_value=None):
            self.assertEqual(planned_desktop_action("ik heb zin in een potje fortnite",
                                                    '{"action":"open","target":"fortnite"}')[1], "Fortnite")


class ResolvesUnknownNames(TestCase):
    def test_verified_guess_is_used_and_remembered(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            ask = Mock(return_value='{"url":"https://supercell.com/en/games/brawlstars/","label":"Brawl Stars"}')
            action = resolve(store, "brawl stars", ask=ask, check=lambda url: True)
            self.assertEqual(action, ("website", "Brawl Stars", "https://supercell.com/en/games/brawlstars/"))
            again = resolve(store, "Brawl  Stars", ask=Mock(side_effect=AssertionError), check=lambda url: False)
            self.assertEqual(again, action)

    def test_unverified_or_missing_guess_opens_best_result(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            ask = Mock(return_value='{"url":"https://verzonnen-site.example/","label":"X"}')
            self.assertEqual(resolve(store, "iets", ask=ask, check=lambda url: False)[0], "lucky")
            self.assertEqual(resolve(store, "iets", ask=None)[2], "https://duckduckgo.com/?q=%5Ciets")
            self.assertEqual(resolve(store, "iets", ask=lambda name: "{}")[0], "lucky")

    def test_only_public_web_addresses(self):
        for url in ("file:///C:/Windows", "http://localhost:8000", "https://192.168.1.1/", "https://user:pw@site.com",
                    "javascript:alert(1)", "https://printer.local/"):
            self.assertIsNone(safe_url(url), url)
        self.assertEqual(proposal('{"url":"https://www.ah.nl/"}'), ("ah.nl", "https://www.ah.nl/"))

    def test_lookup_through_chat(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            guess = json.dumps({"url": "https://supercell.com/en/games/brawlstars/", "label": "Brawl Stars"})
            with patch("jesse.computer.open_chrome") as browser, \
                    patch("jesse.computer.installed_shortcut", return_value=None), \
                    patch.object(app.engine, "ask_destination", return_value=guess), \
                    patch("jesse.resolve.reachable", return_value=True):
                chat = "e" * 32
                task = app.engine.submit(chat, "open brawl stars", None, "auto", None)
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    row = app.store.query("SELECT state FROM tasks WHERE id=?", task)[0]
                    if row["state"] in ("done", "failed"):
                        break
                    sleep(0.01)
                self.assertEqual(row["state"], "done")
                browser.assert_called_once_with("https://supercell.com/en/games/brawlstars/")
                reply = app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant'", chat)
                self.assertIn("Brawl Stars", reply[-1]["text"])


class LivelyReplies(TestCase):
    def test_replies_vary_and_keep_names(self):
        replies = [say("website", label="Netflix") for _ in range(6)]
        self.assertTrue(all("Netflix" in reply for reply in replies))
        self.assertTrue(all(a != b for a, b in zip(replies, replies[1:])))
        for key, lines in LINES.items():
            fields = {name for line in lines for name in ("label", "time", "date") if "{" + name + "}" in line}
            for line in lines:
                self.assertEqual(fields, {name for name in fields if "{" + name + "}" in line}, (key, line))
