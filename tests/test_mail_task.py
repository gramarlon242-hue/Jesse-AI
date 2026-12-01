"""Whole e-mail tasks: look things up, write, open the draft, fill in the recipient, send after an OK."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from jesse import learning, research
from jesse.mail_task import (compose_address, fill_recipient, informs, lookup_query, mail_request, remembered_address,
                             run_mail_task, send_draft)
from jesse.store import Store

DDG = """<div class="result results_links results_links_deep result--ad"><h2 class="result__title">
<a rel="nofollow" class="result__a" href="https://duckduckgo.com/y.js?ad=1">Advertentie</a></h2></div>
<div class="result results_links results_links_deep web-result "><h2 class="result__title">
<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.bibgent.be%2Fopeningsuren&amp;rut=x">
De <b>Krook</b> - openingsuren</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">Maandag tot zaterdag van 10 tot 19 uur. Mail: info@bibgent.be</a></div>
<div class="result results_links results_links_deep web-result "><h2 class="result__title">
<a rel="nofollow" class="result__a" href="https://www.facebook.com/bibgent">Facebook</a></h2></div>"""
PAGE = """<html><head><title>x</title><script>var a = 1;</script></head><body><nav>Menu</nav>
<h1>Openingsuren</h1><p>Ma - za: 10.00 - 19.00 uur</p><p>Zondag gesloten. Contact: info@bibgent.be</p></body></html>"""


class LooksThingsUp(TestCase):
    def test_parses_results_and_pages(self):
        found = research.results(DDG)
        self.assertEqual(found, [{"title": "De Krook - openingsuren", "url": "https://www.bibgent.be/openingsuren",
                                  "snippet": "Maandag tot zaterdag van 10 tot 19 uur. Mail: info@bibgent.be"}])
        text = research.page_text(PAGE)
        self.assertIn("Ma - za: 10.00 - 19.00 uur", text)
        self.assertNotIn("var a", text)
        gathered = research.gather("openingsuren bib gent", fetcher=lambda url: DDG if "duckduckgo" in url else PAGE)
        self.assertEqual(research.emails_in(gathered), ["info@bibgent.be"])
        self.assertIn("bibgent.be/openingsuren", research.material(gathered))

    def test_second_engine_when_the_first_gives_nothing(self):
        import base64
        url = "https://www.dekrook.be/bezoek"
        code = "a1" + base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
        bing = (f'<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?!&amp;&amp;p=x&amp;u={code}&amp;ntb=1">Bezoek '
                '<strong>De Krook</strong></a></h2><p class="b_lineclamp2">Open van 10 tot 19 uur.</p></li>')
        found = research.search("bib", fetcher=lambda address: "<html>geen resultaten</html>" if "duckduckgo" in address else bing)
        self.assertEqual(found, [{"title": "Bezoek De Krook", "url": url, "snippet": "Open van 10 tot 19 uur."}])

    def test_searches_in_the_users_chrome_when_engines_refuse(self):
        opened = []

        def automate(action):
            if action["action"] == "windows":
                return {"windows": [{"id": 3, "title": "openingsuren bib gent - Google Zoeken - Google Chrome", "active": True}]}
            if action["action"] == "read":
                return {"text": "Bibliotheek De Krook\nOpeningsuren: ma-za 10:00-19:00\nzo gesloten"}
            raise AssertionError(action)
        with patch("jesse.research.pause"):
            found = research.via_browser("openingsuren bib gent", opened.append, automate, lambda: None)
        self.assertTrue(opened[0].startswith("https://www.google.com/search?"))
        self.assertIn("ma-za 10:00-19:00", found["sources"][0]["text"])

    def test_offline_search_finds_nothing(self):
        from urllib.error import URLError

        def offline(url):
            raise URLError("offline")
        self.assertEqual(research.search("x", offline), [])


class UnderstandsMailRequests(TestCase):
    def test_parts_of_the_request(self):
        self.assertEqual(mail_request("schrijf een e-mail aan jan@example.com dat ik later kom"),
                         {"to": None, "email": "jan@example.com", "topic": "dat ik later kom", "send": False,
                          "service": None, "tone": None})
        request = mail_request("stuur via outlook een korte mail naar karel dat de vergadering verplaatst is")
        self.assertEqual((request["to"], request["send"], request["service"], request["tone"]), ("karel", True, "Outlook", "korte"))
        self.assertEqual(mail_request("open gmail en schrijf een mail naar jan over het feestje")["service"], "Gmail")
        self.assertEqual(mail_request("mail jan dat ik morgen niet kom")["to"], "jan")
        for chat in ("hoe schrijf ik een goede mail?", "ik heb een mail gestuurd", "stuur geen mail naar jan", "mail is handig"):
            self.assertIsNone(mail_request(chat), chat)

    def test_what_needs_looking_up(self):
        self.assertTrue(informs("over de openingsuren van de bib"))
        self.assertFalse(informs("vraag wanneer ze open zijn"))  # the recipient is asked, nothing to look up
        self.assertFalse(informs("dat ik later kom"))
        self.assertEqual(lookup_query({"topic": "over de openingsuren van de bib"}, "Gent"), "openingsuren bib Gent")

    def test_addresses_from_memory(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            learning.learn(store, "onthoud: het e-mailadres van Jan is jan.peeters@example.com")
            learning.learn(store, "onthoud dat mijn baas Karel heet en zijn mail karel@firma.be is")
            self.assertEqual(remembered_address(store, "jan"), "jan.peeters@example.com")
            self.assertEqual(remembered_address(store, "mijn baas"), "karel@firma.be")
            self.assertIsNone(remembered_address(store, "oma"))

    def test_compose_addresses(self):
        gmail = parse_qs(urlsplit(compose_address("Gmail", "a@b.be", "Hoi", "Tekst")).query)
        self.assertEqual((gmail["to"], gmail["su"], gmail["body"]), (["a@b.be"], ["Hoi"], ["Tekst"]))
        self.assertTrue(compose_address("Outlook", "", "Hoi", "x").startswith("https://outlook.live.com/mail/0/deeplink/compose?"))


class FakeCompose:
    """A browser window with an opened draft: address field, contact suggestions, subject, Ctrl+Enter sends."""

    def __init__(self, contacts=("Jan Peeters jan.peeters@example.com",)):
        self.contacts, self.typed, self.sent, self.log = contacts, "", False, []

    def automate(self, action):
        kind = action["action"]
        self.log.append(kind)
        title = "Postvak IN - Gmail" if self.sent else "Nieuw bericht - Gmail"
        if kind == "windows":
            return {"windows": [{"id": 5, "title": title, "active": True}]}
        if kind == "inspect":
            if self.sent:
                return {"controls": [{"id": "9", "label": "Postvak IN", "type": "ControlType.Text"}]}
            controls = [{"id": "1", "label": "Aan-ontvangers", "type": "ControlType.Edit", "write": True, "focused": True,
                         "value": self.typed, "click": True},
                        {"id": "2", "label": "Onderwerp", "type": "ControlType.Edit", "write": True, "value": "Feestje",
                         "click": True}]
            if self.typed:
                controls += [{"id": f"s{i}", "label": c, "type": "ControlType.ListItem", "click": True}
                             for i, c in enumerate(self.contacts) if self.typed.casefold() in c.casefold()]
            return {"controls": controls}
        if kind == "type":
            self.typed += action["text"]
            return {"done": True}
        if kind == "keys":
            self.sent = action["keys"] == ["CTRL", "ENTER"]
            return {"done": True}
        return {"done": True}


class CarriesOutTheTask(TestCase):
    def test_types_the_recipient_and_picks_the_contact(self):
        screen = FakeCompose()
        window = {"id": 5, "title": "Nieuw bericht - Gmail"}
        self.assertEqual(fill_recipient(screen.automate, lambda: None, window, "jan"), "jan.peeters@example.com")
        self.assertIsNone(fill_recipient(FakeCompose(contacts=()).automate, lambda: None, window, "oma"))
        self.assertTrue(send_draft(screen.automate, lambda: None, window, "Feestje"))

    def run_task(self, prompt, *, contacts=("Jan Peeters jan.peeters@example.com",), confirmed=True, gathered=None):
        screen = FakeCompose(contacts)
        opened, events = [], []
        draft = {"onderwerp": "Feestje", "tekst": "Hoi Jan,\n\nZaterdag is het feest om 20 uur.\n\nGroetjes,\nJesse"}
        with TemporaryDirectory() as folder, patch("jesse.mail_task.pause"), \
                patch("jesse.research.gather", return_value=gathered or {"query": "", "sources": []}):
            store = Store(Path(folder) / "db")
            learning.learn(store, "ik heet Jesse")
            text, pending = run_mail_task(
                mail_request(prompt), store=store, think=lambda prompt, payload: {"feiten": ["open van 10 tot 19 uur"],
                                                                                  "bron": "https://bib.be"},
                write=lambda payload: events.append(("write", payload)) or draft, open_compose=opened.append,
                automate=screen.automate, check=lambda: None, event=lambda kind, data: events.append((kind, data)),
                confirm=lambda question: confirmed)
        return text, pending, opened, events, screen

    def test_prepares_the_draft_and_offers_to_send(self):
        text, pending, opened, events, screen = self.run_task("maak een mail voor jan over het feestje van zaterdag")
        self.assertIn("mail.google.com", opened[0])
        self.assertEqual(parse_qs(urlsplit(opened[0]).query)["su"], ["Feestje"])
        self.assertEqual(pending["to"], "jan.peeters@example.com")  # picked from the contact suggestions
        self.assertFalse(screen.sent)
        self.assertIn("Zal ik hem versturen?", text)
        self.assertEqual(next(data for kind, data in events if kind == "write")["naam_gebruiker"], "Jesse")

    def test_sends_only_after_confirmation(self):
        text, pending, _, _, screen = self.run_task("stuur jan een mail over het feestje")
        self.assertTrue(screen.sent)
        self.assertIsNone(pending)
        self.assertIn("Verstuurd", text)
        text, pending, _, _, screen = self.run_task("stuur jan een mail over het feestje", confirmed=False)
        self.assertFalse(screen.sent)

    def test_looks_up_what_the_mail_tells(self):
        gathered = {"query": "openingsuren bib", "sources": [{"title": "Bib", "url": "https://bib.be", "snippet": "x", "text": "y"}]}
        text, _, _, events, _ = self.run_task("maak een mail voor jan over de openingsuren van de bib", gathered=gathered)
        written = next(data for kind, data in events if kind == "write")
        self.assertEqual(written["opgezochte_feiten"], ["open van 10 tot 19 uur"])
        self.assertIn("**Opgezocht:** open van 10 tot 19 uur ([bron](https://bib.be))", text)

    def test_falls_back_to_searching_in_chrome(self):
        browser = {"query": "q", "sources": [{"title": "Google: q", "url": "https://www.google.com/search?q=q",
                                              "snippet": "", "text": "ma-za 10:00-19:00"}]}
        screen, opened = FakeCompose(), []
        with TemporaryDirectory() as folder, patch("jesse.mail_task.pause"), \
                patch("jesse.research.gather", return_value={"query": "q", "sources": []}), \
                patch("jesse.research.via_browser", return_value=browser) as chrome:
            text, _ = run_mail_task(
                mail_request("maak een mail voor jan over de openingsuren van de bib"), store=Store(Path(folder) / "db"),
                think=lambda prompt, payload: {"feiten": ["ma-za 10:00-19:00"], "bron": "https://www.google.com/search?q=q"},
                write=lambda payload: {"onderwerp": "Openingsuren", "tekst": "Hoi Jan"}, open_compose=opened.append,
                automate=screen.automate, check=lambda: None, event=lambda kind, data: None, confirm=lambda q: False,
                open_page=lambda address: None)
        chrome.assert_called_once()
        self.assertIn("ma-za 10:00-19:00", text)

    def test_unknown_address_is_never_sent(self):
        text, pending, _, _, screen = self.run_task("stuur oma een mail met de groeten", contacts=())
        self.assertFalse(screen.sent)
        self.assertIsNone(pending)
        self.assertIn("vond geen contact", text)


class SendsAfterYes(TestCase):
    def test_yes_sends_exactly_the_offered_draft(self):
        from tests.understanding import Exam
        exam = Exam()
        screen = FakeCompose()
        try:
            store = exam.app.store
            store.submit("1" * 32, "chat", "maak een mail voor jan over het feestje", None)
            store.event("1" * 32, "mail-draft", {"service": "Gmail", "to": "jan.peeters@example.com",
                                                 "subject": "Feestje", "window": 5, "title": "Nieuw bericht - Gmail"})
            store.finish("1" * 32, "chat", "Zal ik hem versturen?", None)
            with patch("jesse.engine.automate", screen.automate), patch("jesse.mail_task.pause"):
                exam.ask("ja", "chat")
            self.assertTrue(screen.sent)
            reply = store.query("SELECT text FROM messages WHERE conversation='chat' AND role='assistant' ORDER BY id DESC LIMIT 1")
            self.assertIn("Verstuurd", reply[0]["text"])
            screen.sent = False
            with patch("jesse.engine.automate", screen.automate):
                exam.ask("ja", "other-chat")  # no draft offered in this chat: nothing is sent
            self.assertFalse(screen.sent)
        finally:
            exam.close()
