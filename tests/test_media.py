from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from jesse.chrome import open_chrome
from jesse.computer import parse_command, perform
from jesse.resources import IMAGE_MODEL, SD_MODEL, Resources
from jesse.tools import execute


class ImageRouting(unittest.TestCase):
    def test_windows_always_uses_jesse_image_engine(self):
        resources = Mock()
        resources.ready.return_value = False
        resources.status.side_effect = [
            [{"id": "diffusion", "state": "downloading", "detail": "Beeldmodel · 32%"}],
            [{"id": "diffusion", "state": "ready"}],
        ]
        check, progress = Mock(), Mock()
        with TemporaryDirectory() as folder, patch("jesse.tools.os", SimpleNamespace(name="nt")), \
                patch("jesse.tools.checkpoints") as external, patch("jesse.tools.time.sleep"), \
                patch("jesse.media.diffusion") as generate:
            target = execute("images", "a red lighthouse", "test", Path(folder), check, "fast",
                             resources=resources, progress=progress)
        external.assert_not_called()
        resources.start.assert_called_once_with("diffusion")
        progress.assert_any_call("Beeldmodel · 32%")
        progress.assert_any_call("Afbeelding lokaal maken…")
        self.assertEqual(generate.call_args.args[2:], (target, "a red lighthouse", check, "fast"))

    def test_new_model_selected_without_discarding_an_existing_complete_model(self):
        with TemporaryDirectory() as folder:
            resources = Resources(Path(folder))
            self.assertEqual(resources.model("diffusion").name, IMAGE_MODEL.filename)
            with patch("jesse.resources.file_size", return_value=SD_MODEL.size):
                self.assertEqual(resources.model("diffusion").name, SD_MODEL.filename)


class WindowsCommands(unittest.TestCase):
    def test_web_address_is_passed_directly_to_chrome(self):
        path = Path("chrome.exe")
        with patch("jesse.chrome.chrome_path", return_value=path), patch("jesse.chrome.subprocess.Popen") as launch:
            open_chrome("https://www.roblox.com/")
            self.assertEqual(launch.call_args.args[0], ["chrome.exe", "--no-first-run", "https://www.roblox.com/"])
            with self.assertRaises(ValueError):
                open_chrome("file:///C:/Windows")
            self.assertEqual(launch.call_count, 1)
        with patch("jesse.chrome.chrome_path", return_value=None):
            with self.assertRaisesRegex(ValueError, "Google Chrome"):
                open_chrome("https://www.roblox.com/")

    def test_chrome_retries_in_a_restricted_windows_job(self):
        with patch("jesse.chrome.chrome_path", return_value=Path("chrome.exe")), \
                patch("subprocess.CREATE_BREAKAWAY_FROM_JOB", 1, create=True), \
                patch("subprocess.Popen", side_effect=[PermissionError(), Mock()]) as launch:
            open_chrome("https://drive.google.com/")
        self.assertEqual([call.args[0] for call in launch.call_args_list],
                         [["chrome.exe", "--no-first-run", "https://drive.google.com/"]] * 2)
        self.assertNotIn("creationflags", launch.call_args.kwargs)

    def test_roblox_is_opened_by_windows_without_model_inference(self):
        with patch("jesse.computer.open_chrome") as start:
            action = parse_command("ga naar roblox")
            self.assertEqual(action, ("website", "Roblox", "https://www.roblox.com/"))
            reply, artifact = perform(action, None)
            self.assertIn("Roblox", reply)
            self.assertIsNone(artifact)
            start.assert_called_once_with("https://www.roblox.com/")
        self.assertIsNone(parse_command("ga naar file:///C:/Windows"))

    def test_compound_roblox_command_selects_the_exact_experience(self):
        action = parse_command("ga naar roblox en speel steal a creature")
        self.assertEqual(action, ("roblox_game", "Steal a Creature", "107203649927250"))
        self.assertEqual(parse_command("open steal a creature op roblox"),
                         ("website", "Steal a Creature", "https://www.roblox.com/games/107203649927250"))
        self.assertEqual(parse_command('Speel "Steal a Creature" op Roblox!'), action)
        with patch("jesse.computer.os.startfile", create=True) as start:
            result, _ = perform(action, None)
            start.assert_called_once_with("roblox://placeId=107203649927250")
            self.assertIn("gevraagd", result)
        with patch("jesse.computer.os.startfile", create=True, side_effect=OSError), \
                patch("jesse.computer.open_chrome") as chrome:
            result, _ = perform(action, None)
            chrome.assert_called_once_with("https://www.roblox.com/games/107203649927250")
            self.assertIn("Klik daar op Spelen", result)

    def test_unfamiliar_roblox_title_opens_search_and_other_games_are_not_intercepted(self):
        self.assertEqual(parse_command("Speel Een onbekend spel op Roblox"),
                         ("roblox_search", "Een onbekend spel",
                          "https://www.roblox.com/discover/?Keyword=Een+onbekend+spel"))
        self.assertIsNone(parse_command("Speel wat muziek"))

    def test_create_a_creature_search_does_not_launch_a_different_game(self):
        action = parse_command("open create a creature")
        self.assertEqual(action, ("roblox_search", "Create a Creature",
                                  "https://www.roblox.com/discover/?Keyword=Create+a+Creature"))
        with patch("jesse.computer.open_chrome") as chrome:
            answer, artifact = perform(action, None)
            chrome.assert_called_once_with(action[2])
            self.assertIn("gezocht", answer)
            self.assertIsNone(artifact)
