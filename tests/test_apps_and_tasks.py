"""Installed apps and games before websites, and longer screen tasks such as reading the newest e-mail."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from jesse import installed
from jesse.computer import parse_command, prefer_installed, spoken_name
from jesse.desktop_agent import hint_for, interactive_request, mail_service, phrase_seen, run_agent
from jesse.installed import Entry
from jesse.store import Store

APPS = [Entry("Spotify", "app", "start", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
        Entry("WhatsApp", "app", "start", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
        Entry("Discord", "app", "start", "com.squirrel.Discord.Discord"),
        Entry("Epic Games Launcher", "app", "start", "Epic!Launcher"),
        Entry("Google Chrome", "app", "start", "Chrome"),
        Entry("Mail", "app", "start", "microsoft.windowscommunicationsapps!mail"),
        Entry("Muziek", "app", "start", "Microsoft.ZuneMusic!App"),
        Entry("Rocket League", "game", "epic", "com.epicgames.launcher://apps/sugar%3A9773aa%3ASugar?action=launch&silent=true"),
        Entry("Counter-Strike 2", "game", "steam", "steam://rungameid/730"),
        Entry("Minecraft Launcher", "app", "start", "Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft")]
FORTNITE = Entry("Fortnite", "game", "epic",
                 "com.epicgames.launcher://apps/fn%3A4fe75bbc5a674f4f9b356b5c90567da5%3AFortnite?action=launch&silent=true")


def decide(prompt, entries=APPS):
    return prefer_installed(parse_command(prompt), prompt, entries)


class OpensTheAppNotTheWebsite(TestCase):
    def test_installed_apps_and_games(self):
        self.assertEqual(decide("open spotify")[:2], ("launch", "Spotify"))
        self.assertEqual(decide("open whatsapp")[0], "launch")
        self.assertEqual(decide("kan je discord openen")[2], "shell:AppsFolder\\com.squirrel.Discord.Discord")
        self.assertEqual(decide("speel rocket league")[2], APPS[7].target)
        self.assertEqual(decide("start cs2")[2], "steam://rungameid/730")
        self.assertEqual(decide("open minecraft")[1], "Minecraft Launcher")
        self.assertEqual(decide("open de app spotify")[0], "launch")

    def test_fortnite_goes_through_epic(self):
        self.assertEqual(decide("ik wil fortnite spelen", APPS + [FORTNITE])[2], FORTNITE.target)
        missing = decide("open fortnite")  # Epic is installed, Fortnite is not
        self.assertEqual(missing[:2], ("launcher", "Fortnite"))
        self.assertEqual(missing[2], "shell:AppsFolder\\Epic!Launcher")
        self.assertEqual(decide("open fortnite", [])[0], "website")  # nothing installed: the website

    def test_web_stays_web(self):
        self.assertEqual(decide("open spotify in chrome")[0], "website")
        self.assertEqual(decide("open de website van spotify")[0], "website")
        self.assertEqual(decide("open google")[0], "website")  # Chrome is not Google
        self.assertEqual(decide("open youtube")[0], "website")
        self.assertEqual(decide("open mrbeast")[2], "https://www.youtube.com/@MrBeast")
        self.assertEqual(decide("open mail")[0], "choose_site")  # still asks Gmail or Outlook
        for chat in ("speel muziek", "speel wat muziek", "speel een spelletje met mij", "ik wil slapen", "ik wil een pizza"):
            self.assertEqual(decide(chat), parse_command(chat), chat)

    def test_spoken_names(self):
        for prompt, name in (("start fortnite op mijn pc", "fortnite"), ("ik wil fortnite spelen", "fortnite"),
                             ("laten we fortnite spelen", "fortnite"), ("kan je discord openen", "discord"),
                             ("open de app spotify", "spotify")):
            self.assertEqual(spoken_name(prompt), name, prompt)


class ReadsWhatIsInstalled(TestCase):
    def test_epic_and_steam_manifests(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            manifests = root / "Epic/EpicGamesLauncher/Data/Manifests"
            manifests.mkdir(parents=True)
            (manifests / "a.item").write_text(json.dumps({
                "DisplayName": "Fortnite", "AppName": "Fortnite", "CatalogNamespace": "fn",
                "CatalogItemId": "4fe75bbc5a674f4f9b356b5c90567da5"}))
            (manifests / "b.item").write_text(json.dumps({
                "DisplayName": "Half installed", "AppName": "X", "CatalogNamespace": "x", "CatalogItemId": "y",
                "bIsIncompleteInstall": True}))
            self.assertEqual(installed.epic_games(root), [FORTNITE])
            steam = root / "Steam"
            (steam / "steamapps").mkdir(parents=True)
            (steam / "steamapps/appmanifest_730.acf").write_text('"AppState"\n{\n\t"appid"\t\t"730"\n\t"name"\t\t"Counter-Strike 2"\n}')
            (steam / "steamapps/appmanifest_228980.acf").write_text('"appid" "228980"\n"name" "Steamworks Common Redistributables"')
            self.assertEqual(installed.steam_games(steam), [Entry("Counter-Strike 2", "game", "steam", "steam://rungameid/730")])

    def test_matching_prefers_exact_names(self):
        self.assertEqual(installed.find("epic games", APPS).name, "Epic Games Launcher")
        self.assertIsNone(installed.find("google", APPS, minimum=95))
        self.assertIsNone(installed.find("x", APPS))
        with patch("jesse.installed.os.name", "posix"):
            self.assertEqual(installed.index(refresh=True), [])


class LongerScreenTasks(TestCase):
    def test_reading_tasks_use_the_task_loop(self):
        for prompt in ("open gmail en lees mijn laatste mail", "lees mijn laatste mail in gmail",
                       "open outlook en check of ik een mail van jan heb", "open gmail en open de eerste mail"):
            self.assertTrue(interactive_request(prompt, parse_command(prompt)), prompt)
        for prompt in ("open youtube en zoek naar minecraft", "open Gmail en schrijf een e-mail", "open gmail",
                       "hoe lees ik mijn mail in gmail?", "open spotify en open youtube"):
            self.assertFalse(interactive_request(prompt, parse_command(prompt)), prompt)

    def test_mail_service_from_request_or_memory(self):
        from jesse import learning
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            self.assertEqual(mail_service(store, "lees mijn laatste mail in Outlook"), "Outlook")
            self.assertIsNone(mail_service(store, "lees mijn laatste mail"))
            learning.learn(store, "met mail bedoel ik gmail")
            self.assertEqual(mail_service(store, "lees mijn laatste mail"), "Gmail")

    def test_hints_and_evidence(self):
        rows = {"controls": [{"id": "9", "label": "Zoeken", "type": "ControlType.Edit", "click": True},
                             {"id": "2,0", "label": "ongelezen, Bol.com, Je bestelling is onderweg, 10:24",
                              "type": "ControlType.DataItem", "click": True}]}
        self.assertIn("2,0", hint_for("lees mijn laatste mail", rows))
        self.assertIsNone(hint_for("lees mijn mail van jan", rows))
        visible = "jan peeters, afspraak vrijdag, hoi! kunnen we vrijdag om 15 uur afspreken?"
        self.assertTrue(phrase_seen("Er is een e-mail van Jan Peeters", visible))
        self.assertFalse(phrase_seen("De mail is gelezen", visible))

    def test_reads_the_newest_mail_and_answers_from_its_text(self):
        state = {"page": "inbox"}
        body = "Van: Bol.com\nOnderwerp: Je bestelling is onderweg\nJe pakket wordt morgen bezorgd."

        def automate(action):
            kind = action["action"]
            title = "Postvak IN - Gmail" if state["page"] == "inbox" else "Je bestelling is onderweg - Gmail"
            if kind == "windows":
                return {"windows": [{"id": 7, "title": title, "pid": 1, "active": True}], "folders": {}}
            if kind == "inspect":
                rows = [{"id": "2,0", "label": "ongelezen, Bol.com, Je bestelling is onderweg, 10:24",
                         "type": "ControlType.DataItem", "click": True, "write": False}]
                return {"controls": rows if state["page"] == "inbox" else [
                    {"id": "3,0", "label": "Je bestelling is onderweg", "type": "ControlType.Text", "click": False}]}
            if kind == "click":
                state["page"] = "mail"
                return {"done": True}
            if kind == "read":
                return {"text": body}
            raise AssertionError(kind)

        answers = iter([
            '{"plan": ["Open Gmail in Chrome", "Klik de bovenste mail", "Lees de mail"]}',
            '{"action": "click", "element": "2,0"}',
            '{"action": "read"}',
            '{"action": "done", "summary": "gelezen", "evidence": "Je bestelling is onderweg"}',
            '{"answer": "De nieuwste mail is van Bol.com: je bestelling is onderweg en komt morgen."}',
        ])
        seen = []

        def decide(instruction, payload, screenshot):
            seen.append(payload)
            return next(answers)

        with patch("jesse.desktop_agent.automate", automate):
            result = run_agent("open gmail en lees mijn laatste mail", decide, lambda target: "geopend",
                               lambda: None, lambda kind, data: None, done=["Gmail is geopend in Chrome"])
        self.assertEqual(result, "De nieuwste mail is van Bol.com: je bestelling is onderweg en komt morgen.")
        self.assertIn("2,0", seen[1]["hint"])                    # the model was told which row is newest
        self.assertEqual(seen[1]["plan"], ["Klik de bovenste mail", "Lees de mail"])  # no re-opening Gmail
        self.assertEqual(seen[-1]["read_text"], body)            # the answer is based on the read text
