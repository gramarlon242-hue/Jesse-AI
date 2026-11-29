from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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
    def test_roblox_is_opened_by_windows_without_model_inference(self):
        with patch("jesse.computer.os.startfile", create=True) as start:
            action = parse_command("ga naar roblox")
            self.assertEqual(action, ("website", "Roblox", "https://www.roblox.com/"))
            self.assertEqual(perform(action, None), ("Windows heeft Roblox in je browser geopend.", None))
            start.assert_called_once_with("https://www.roblox.com/")
        self.assertIsNone(parse_command("ga naar file:///C:/Windows"))
