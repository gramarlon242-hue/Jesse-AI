from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from jesse.tools import execute


class ImageRouting(unittest.TestCase):
    def test_windows_always_uses_jesse_image_engine(self):
        resources = Mock()
        resources.ready.return_value = False
        resources.status.side_effect = [
            [{"id": "diffusion", "state": "downloading", "detail": "Beeldmodel · 32%"}],
            [{"id": "diffusion", "state": "ready"}],
        ]
        check, step = Mock(), Mock()
        with TemporaryDirectory() as folder, patch("jesse.tools.os", SimpleNamespace(name="nt")), \
                patch("jesse.tools.checkpoints") as external, patch("jesse.tools.time.sleep"), \
                patch("jesse.media.diffusion") as generate:
            target = execute("images", "a red lighthouse", "test", Path(folder), check, "fast",
                             resources=resources, step=step)
        external.assert_not_called()
        resources.start.assert_called_once_with("diffusion")
        step.assert_any_call("Beeldmodel · 32%")
        step.assert_any_call("Afbeelding lokaal genereren")
        self.assertEqual(generate.call_args.args[2:], (target, "a red lighthouse", check, "fast"))
