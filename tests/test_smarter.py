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
                           "start mrbeast", "ga naar mrbeast"):
                with self.subTest(prompt=prompt):
                    self.assertEqual(parse_command(prompt), channel)
            self.assertEqual(parse_command("zet netflix aan")[1], "Netflix")
            self.assertEqual(parse_command("laat me tiktok zien")[1], "TikTok")
            self.assertEqual(parse_command("open twitter")[2], "https://x.com/")

    def test_youtube_searches(self):
        self.assertEqual(parse_command("zet mrbeast op youtube"), ("youtube_play", "mrbeast", "top"))
        self.assertEqual(parse_command("speel katten op YouTube"), ("youtube_play", "katten", "top"))
        for prompt in ("zoek katten op youtube", "open youtube en zoek katten",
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
            action = resolve(store, "brawl stars", ask=ask, check=lambda url, name: True)
            self.assertEqual(action, ("website", "Brawl Stars", "https://supercell.com/en/games/brawlstars/"))
            again = resolve(store, "Brawl  Stars", ask=Mock(side_effect=AssertionError), check=lambda url, name: False)
            self.assertEqual(again, action)

    def test_unverified_or_missing_guess_opens_best_result(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            ask = Mock(return_value='{"url":"https://verzonnen-site.example/","label":"X"}')
            self.assertEqual(resolve(store, "iets", ask=ask, check=lambda url, name: False)[0], "lucky")
            self.assertEqual(resolve(store, "iets", ask=None)[2], "https://duckduckgo.com/?q=%5Ciets")
            self.assertEqual(resolve(store, "iets", ask=lambda name: "{}")[0], "lucky")

    def test_guess_must_match_the_request(self):
        from jesse.resolve import related
        self.assertFalse(related("mijn bank", "Albert Heijn", "https://www.ah.nl/"))
        self.assertTrue(related("brawl stars", "Brawl Stars", "https://supercell.com/en/games/brawlstars/"))
        self.assertTrue(related("valorant", "Valorant", "https://playvalorant.com/"))
        self.assertTrue(related("ah", "Albert Heijn", "https://www.ah.nl/"))
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            ask = Mock(return_value='{"url":"https://www.ah.nl/","label":"Albert Heijn"}')
            self.assertEqual(resolve(store, "mijn bank", ask=ask, check=lambda url, name: True)[0], "lucky")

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


class ThinksAndLooksThingsUp(TestCase):
    def run_chat(self, prompt, stream, facts=None, device="Vulkan", mode="auto"):
        from jesse.__main__ import App as JesseApp
        with TemporaryDirectory() as folder, JesseApp(0, Path(folder), None) as app:
            setup = Mock()
            setup.status.return_value = {"state": "done", "detail": "", "device": device}
            app.models.managed = setup
            app.models.candidates = Mock(return_value=[{"name": "Testmodel"}])
            app.models.stream = stream
            app.engine.facts = Mock(return_value=facts)
            task = app.engine.submit("f" * 32, prompt, None, mode, None)
            deadline = monotonic() + 4
            while monotonic() < deadline:
                row = app.store.query("SELECT state,detail FROM tasks WHERE id=?", task)[0]
                if row["state"] in ("done", "failed"):
                    break
                sleep(0.01)
            self.assertEqual(row["state"], "done", row)
            reply = app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant'", "f" * 32)
            return reply[-1]["text"]

    def test_hard_questions_reason_first(self):
        calls = []

        def stream(model, messages, **options):
            calls.append(options)
            if options.get("thinking"):
                options["thinking"]("Eerst de stappen op een rij…")
            yield "Omdat blauw licht meer verstrooid wordt."
        self.assertIn("blauw", self.run_chat("Waarom is de lucht blauw?", stream, mode='balanced'))
        self.assertIn("thinking", calls[0])
        self.assertGreater(calls[0]["max_tokens"], 768)
        calls.clear()
        self.run_chat("Waarom is de lucht blauw?", stream, device='Vulkan', mode='auto')
        self.assertNotIn('thinking', calls[0])
        calls.clear()
        self.run_chat("Waarom is de lucht blauw?", stream, device="CPU")
        self.assertNotIn("thinking", calls[0])  # minutes on a processor: answer straight away
        calls.clear()
        self.run_chat("Waarom is de lucht blauw?", stream, device="CPU", mode="quality")
        self.assertIn("thinking", calls[0])

    def test_falls_back_when_reasoning_uses_the_whole_budget(self):
        calls = []

        def stream(model, messages, **options):
            calls.append(options)
            if options.get("thinking"):
                options["thinking"]("…")
                return
            yield "Kort antwoord."
        self.assertEqual(self.run_chat("Leg uit hoe een raket werkt", stream), "Kort antwoord.")
        self.assertNotIn("thinking", calls[-1])

    def test_small_talk_stays_fast_and_facts_are_cited(self):
        seen = []

        def stream(model, messages, **options):
            seen.append((options, messages[-1]["content"]))
            yield "Jimmy Donaldson, de grootste YouTuber ter wereld!"
        source = {"title": "MrBeast", "text": "Jimmy Donaldson is een Amerikaanse youtuber.",
                  "url": "https://nl.wikipedia.org/wiki/MrBeast"}
        reply = self.run_chat("wie is mrbeast?", stream, facts=source)
        self.assertNotIn("thinking", seen[0][0])
        self.assertIn("Jimmy Donaldson is een Amerikaanse youtuber.", seen[0][1])
        self.assertIn("https://nl.wikipedia.org/wiki/MrBeast", reply)

    def test_fact_questions_are_recognised(self):
        from jesse.knowledge import subject
        self.assertEqual(subject("wie is mrbeast?"), "mrbeast")
        self.assertEqual(subject("vertel me iets over de Eiffeltoren"), "Eiffeltoren")
        for question in ("hoe gaat het?", "wat is 3+4", "wie ben jij?", "wat is dat?"):
            self.assertIsNone(subject(question), question)


class PicksTheSmartestModelThatFits(TestCase):
    def test_nine_billion_needs_sixteen_gigabytes_eight_threads_and_a_graphics_card(self):
        from jesse.desktop_setup import DETAILED, SMART, preferred_chat_model
        gib = 1024 ** 3
        with TemporaryDirectory() as folder, patch("jesse.desktop_setup.shutil.disk_usage",
                                                   return_value=Mock(free=100 * gib)):
            self.assertIs(preferred_chat_model(16 * gib, Path(folder), 12, graphics=True), SMART)
            self.assertIs(preferred_chat_model(16 * gib, Path(folder), 12), DETAILED)  # processor only: fast 4B
            self.assertIs(preferred_chat_model(16 * gib, Path(folder), 4, graphics=True), DETAILED)
            self.assertIs(preferred_chat_model(12 * gib, Path(folder), 12, graphics=True), DETAILED)


class FollowsTheConversation(TestCase):
    def test_everyday_web_searches(self):
        cases = {"kan je zoeken naar de beste minecraft tips": "de beste minecraft tips",
                 "google beste pizza in gent": "beste pizza in gent",
                 "kan je even recepten met kip opzoeken?": "recepten met kip"}
        for prompt, query in cases.items():
            self.assertEqual(parse_command(prompt)[:2], ("web_search", query), prompt)
        self.assertIsNone(parse_command("zoek een mooie naam voor mijn hond"))
        self.assertEqual(parse_command("wat kan je allemaal?")[0], "help")

    def test_his_channel_after_asking_about_someone(self):
        from jesse.engine import pronoun_target
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            store.submit("1" * 32, "c", "wie is IShowSpeed", None)
            store.finish("1" * 32, "c", "Een YouTuber.", None)
            store.submit("2" * 32, "c", "open zijn kanaal", None)
            self.assertEqual(pronoun_target(store, "c", "2" * 32, "zijn kanaal")[2], "https://www.youtube.com/@IShowSpeed")
            self.assertEqual(pronoun_target(store, "c", "2" * 32, "zijn YouTube-kanaal")[1], "IShowSpeed op YouTube")
            self.assertEqual(pronoun_target(store, "c", "2" * 32, "zijn insta"), ("lookup", "IShowSpeed instagram", None))
            self.assertIsNone(pronoun_target(store, "c", "2" * 32, "zijn rekenmachine"))

    def test_yes_accepts_the_offer_in_the_last_answer(self):
        from jesse.engine import YES, offered_action
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            store.submit("1" * 32, "c", "wie is MrBeast", None)
            store.finish("1" * 32, "c", "Een YouTuber! **Wil je dat ik zijn kanaal open?** 😄", None)
            self.assertEqual(offered_action(store, "c"), "Wil je dat ik zijn kanaal open?")
        for answer in ("ja", "Ja graag!", "doe maar", "oké"):
            self.assertTrue(YES.fullmatch(answer), answer)
        self.assertFalse(YES.fullmatch("ja maar eerst iets anders"))
