import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import Mock, patch

from jesse.__main__ import App
from jesse.computer import parse_command, perform
from jesse.windows_actions import system_action


class DesktopActions(TestCase):
    def test_screenshot_sequence_runs_the_browser_without_inference(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            app.models.candidates = Mock(side_effect=AssertionError("unexpected inference"))
            with patch("jesse.computer.open_chrome") as chrome:
                for prompt in ("open roblox op google", "nee roblox openen op google", "jij doet het voor mij",
                               "hoe laat is het", "hallo"):
                    task = app.engine.submit("a" * 32, prompt, None, "auto", None)
                    limit = monotonic() + 3
                    while monotonic() < limit:
                        row = app.store.query("SELECT state,model FROM tasks WHERE id=?", task)[0]
                        if row["state"] in ("done", "failed"):
                            break
                        sleep(0.01)
                    self.assertEqual(row["state"], "done")
                    self.assertIsNone(row["model"])
                self.assertEqual([x.args[0] for x in chrome.call_args_list], ["https://www.roblox.com/"] * 3)
            app.models.candidates.assert_not_called()

    def test_explicit_browser_targets_and_questions(self):
        self.assertEqual(parse_command("kun je Roblox op Google Chrome openen?")[0], "website")
        self.assertIn("google.com/search?q=katten", parse_command("zoek katten op google")[2])
        self.assertEqual(parse_command("open voorbeeld.nl in Chrome")[2], "https://voorbeeld.nl")
        self.assertIsNone(parse_command("hoe zet ik mijn pc uit?"))
        self.assertIsNone(parse_command("zet mijn pc niet uit"))

    def test_shutdown_requires_confirmation_and_checks_cancellation(self):
        self.assertEqual(parse_command("kan jij mijn computer afzetten?")[0], "shutdown")
        with patch("jesse.windows_actions.confirm", return_value=False), patch("subprocess.run") as run:
            self.assertIn("geannuleerd", system_action("shutdown", None, lambda: None))
            run.assert_not_called()
        with patch("jesse.windows_actions.confirm", return_value=True), patch("subprocess.run") as run, \
             patch.dict(os.environ, SystemRoot="C:/Windows"), patch("subprocess.CREATE_NO_WINDOW", 0, create=True):
            with self.assertRaises(InterruptedError):
                system_action("shutdown", None, Mock(side_effect=InterruptedError))
            run.assert_not_called()
            system_action("shutdown", None, lambda: None)
            self.assertEqual(run.call_args.args[0][1:], ["/s", "/t", "0"])

    def test_click_resolves_one_named_control(self):
        action = parse_command('klik op "Volgende" in Testvenster')
        with patch("jesse.computer.automate", side_effect=[
            {"windows": [{"title": "Testvenster", "id": 7}]},
            {"controls": [{"label": "Volgende", "click": True, "id": "1,2"}]},
            {"done": True}
        ]) as automation:
            self.assertIn("geklikt", perform(action, None)[0])
            self.assertEqual(automation.call_args.args[0]["element"], "1,2")

    def test_model_proposal_needs_a_literal_supported_target(self):
        from jesse.engine import indirect_desktop_request, planned_desktop_action
        prompt = "Zou je mij even naar GitHub kunnen brengen?"
        self.assertTrue(indirect_desktop_request(prompt))
        self.assertEqual(planned_desktop_action(prompt, '{"action":"open","target":"GitHub"}')[2],
                         "https://github.com/")
        self.assertIsNone(planned_desktop_action(prompt, '{"action":"open","target":"YouTube"}'))
        self.assertIsNone(planned_desktop_action(prompt, '{"action":"shutdown","target":"GitHub"}'))
        self.assertFalse(indirect_desktop_request("Kan je uitleg geven over een website openen?"))

    def test_recycle_only_the_confirmed_path(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "voorbeeld.txt"
            path.write_text("test")
            with patch("jesse.windows_actions.personal_path", return_value=path), \
                 patch("jesse.windows_actions.ctypes.windll", create=True) as native, \
                 patch("jesse.windows_actions.confirm", side_effect=[False, True]) as confirm, \
                 patch("jesse.windows_actions.recycle", return_value=True) as recycle, \
                 patch.dict(os.environ, SystemRoot="C:/Windows", ProgramFiles="C:/Program Files"):
                native.kernel32.GetDriveTypeW.return_value = 3
                self.assertIn("geannuleerd", system_action("recycle", str(path), lambda: None))
                recycle.assert_not_called()
                self.assertIn("Prullenbak", system_action("recycle", str(path), lambda: None))
                recycle.assert_called_once_with(path)
                self.assertIn(str(path), confirm.call_args.args[0])
