"""Speed without cutting corners: model checks are remembered, the right model for the hardware."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from jesse.downloads import marker_for, move_verified, verified_file


class Model:
    def __init__(self, data):
        self.size, self.digest = len(data), hashlib.sha256(data).hexdigest()


class RemembersVerifiedModels(TestCase):
    def test_hash_runs_once_until_the_file_changes(self):
        data = b"model weights" * 1000
        model = Model(data)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.gguf"
            path.write_bytes(data)
            real = hashlib.file_digest
            with patch("jesse.downloads.hashlib.file_digest", side_effect=real) as digest:
                self.assertTrue(verified_file(path, model))
                self.assertTrue(verified_file(path, model))
                self.assertTrue(verified_file(path, model))
            self.assertEqual(digest.call_count, 1)  # the next starts skip the multi-gigabyte hash
            # Same size, different content and time: the note no longer matches and the hash runs again.
            path.write_bytes(data[:-1] + b"X")
            os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 5_000_000_000))
            self.assertFalse(verified_file(path, model))
            self.assertFalse(marker_for(path).exists())

    def test_wrong_size_or_digest_is_never_accepted(self):
        model = Model(b"abc")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "m.gguf"
            path.write_bytes(b"abcd")
            self.assertFalse(verified_file(path, model))
            path.write_bytes(b"abd")
            self.assertFalse(verified_file(path, model))
            self.assertFalse(verified_file(Path(folder) / "missing.gguf", model))

    def test_a_finished_download_keeps_its_note(self):
        data = b"downloaded"
        model = Model(data)
        with TemporaryDirectory() as folder:
            partial, target = Path(folder) / "m.part", Path(folder) / "m.gguf"
            partial.write_bytes(data)
            self.assertTrue(verified_file(partial, model))
            move_verified(partial, target)
            with patch("jesse.downloads.hashlib.file_digest", side_effect=AssertionError("hashed again")):
                self.assertTrue(verified_file(target, model))


class FitsTheHardware(TestCase):
    def test_threads_follow_physical_cores(self):
        from jesse.desktop_setup import cpu_threads
        self.assertEqual(cpu_threads({"threads": 8, "cores": 4}), (4, 4))     # no hyperthreads fighting
        self.assertEqual(cpu_threads({"threads": 32, "cores": 16}), (8, 16))  # prompt reading uses all cores
        self.assertEqual(cpu_threads({"threads": 8}), (4, 4))                 # unknown cores: assume two per core
        self.assertEqual(cpu_threads({"threads": 4}), (4, 4))
        self.assertEqual(cpu_threads({"threads": None}), (1, 1))

    def test_only_a_real_graphics_card_counts(self):
        from jesse.desktop_setup import dedicated_graphics
        self.assertTrue(dedicated_graphics({"vram": [{"name": "NVIDIA GeForce RTX 3060", "vram_mib": 12288}]}))
        self.assertTrue(dedicated_graphics({"vram": [{"name": "AMD Radeon RX 6600", "vram_mib": 4095}]}))
        self.assertFalse(dedicated_graphics({"vram": [{"name": "Intel(R) UHD Graphics", "vram_mib": 2048}]}))
        self.assertFalse(dedicated_graphics({"vram": [{"name": "Microsoft Basic Display Adapter", "vram_mib": 8192}]}))
        self.assertFalse(dedicated_graphics({}))


class WarmsThePromptCache(TestCase):
    def test_the_first_question_shares_the_warmed_start(self):
        from jesse.engine import Engine, chat_instruction, DESKTOP_PLANNER
        engine = Engine.__new__(Engine)
        engine.computer = True
        prompts = engine.warm_prompts()
        self.assertEqual(prompts[0][0]["content"], DESKTOP_PLANNER)
        warmed = prompts[-1][0]["content"]  # chat last: it stays in the active slot
        self.assertEqual(warmed, chat_instruction(True))
        # Personal memories come after the fixed text, so the cached start still matches.
        self.assertTrue(chat_instruction(True, '{"naam":"Jesse"}').startswith(warmed))

    def test_warm_up_sends_tiny_requests_after_launch(self):
        from jesse.desktop_setup import DesktopSetup, SMART
        setup = DesktopSetup.__new__(DesktopSetup)
        setup.model, setup.vision = SMART, False
        import threading
        setup.stopped = threading.Event()
        setup.connection = lambda: ("http://x", {}, SMART.name, 1)
        setup.warmup = lambda: [[{"role": "system", "content": "a"}], [{"role": "system", "content": "b"}]]
        sent = []
        with patch("jesse.desktop_setup.read_json", side_effect=lambda base, path, payload, **k: sent.append(payload)):
            setup.warm("http://x", {})
        self.assertEqual([p["messages"][0]["content"] for p in sent], ["a", "b"])
        self.assertTrue(all(p["max_tokens"] == 1 and p["cache_prompt"] for p in sent))
        self.assertEqual(sent[0]["chat_template_kwargs"], {"enable_thinking": False})

    def test_a_failing_warm_up_never_breaks_chat(self):
        from jesse.desktop_setup import DesktopSetup, SMART
        import threading
        setup = DesktopSetup.__new__(DesktopSetup)
        setup.model, setup.stopped = SMART, threading.Event()
        setup.connection = lambda: ("http://x", {}, SMART.name, 1)
        setup.warmup = lambda: [[{"role": "system", "content": "a"}]]
        with patch("jesse.desktop_setup.read_json", side_effect=OSError("down")):
            setup.warm("http://x", {})  # no exception


class MovesToTheFasterFile(TestCase):
    def setup(self, folder, choice=None):
        from jesse.desktop_setup import DesktopSetup
        data = Path(folder)
        binary = data / "engine"
        binary.touch()
        with patch.object(DesktopSetup, "install"):
            setup = DesktopSetup({"ram_bytes": 16 * 1024**3, "threads": 4}, binary, data, choice=choice)
        setup.directory.mkdir(parents=True, exist_ok=True)
        return setup

    def test_the_old_file_keeps_chatting_while_the_fast_one_downloads(self):
        from jesse.desktop_setup import DETAILED, PREVIOUS
        older = PREVIOUS[DETAILED.name]
        with TemporaryDirectory() as folder:
            setup = self.setup(folder, DETAILED)
            started, fetched = [], []
            with patch("jesse.desktop_setup.verified_file", side_effect=lambda path, model: model is older), \
                    patch.object(setup, "launch", side_effect=lambda target, *a: started.append((target.name, setup.model)) or True), \
                    patch.object(setup, "fetch_quietly", side_effect=lambda model, target: fetched.append((model, target.name))):
                setup.run()
                setup.upgrade.join(5)
            self.assertEqual(started, [(older.filename, DETAILED)])  # same model, no waiting
            self.assertEqual(fetched, [(DETAILED, DETAILED.filename)])

    def test_once_the_fast_file_is_there_the_old_one_is_removed(self):
        from jesse.desktop_setup import DETAILED, PREVIOUS
        older = PREVIOUS[DETAILED.name]
        with TemporaryDirectory() as folder:
            setup = self.setup(folder, DETAILED)
            old = setup.directory / older.filename
            old.write_bytes(b"x")
            old.with_name(old.name + ".verified").write_text("{}")
            started = []
            with patch("jesse.desktop_setup.verified_file", side_effect=lambda path, model: model is DETAILED), \
                    patch.object(setup, "launch", side_effect=lambda target, *a: started.append(target.name) or True):
                setup.run()
            self.assertEqual(started, [DETAILED.filename])
            self.assertFalse(old.exists())
            self.assertFalse(old.with_name(old.name + ".verified").exists())
            self.assertIsNone(setup.upgrade)

    def test_choices_count_the_old_file_as_downloaded(self):
        from jesse.desktop_setup import DETAILED, PREVIOUS, model_choices
        older = PREVIOUS[DETAILED.name]
        with TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "models").mkdir()
            with patch("jesse.desktop_setup.file_size", side_effect=lambda path: older.size if path.name == older.filename else 0):
                row = next(row for row in model_choices(data) if row["name"] == DETAILED.name)
            self.assertTrue(row["downloaded"])

    def test_the_fast_files_are_q4_0(self):
        from jesse.desktop_setup import ASSISTANT, DETAILED, SMART
        for model in (ASSISTANT, DETAILED, SMART):
            self.assertTrue(model.filename.endswith("-Q4_0.gguf"), model.filename)
            self.assertEqual(len(model.digest), 64)


class RemembersGraphicsDrivers(TestCase):
    def test_the_driver_question_is_asked_once(self):
        from jesse.desktop_setup import DesktopSetup
        with TemporaryDirectory() as folder:
            data = Path(folder)
            runtime = data / "llama-server.exe"
            runtime.write_bytes(b"engine")
            with patch.object(DesktopSetup, "install"):
                setup = DesktopSetup({"ram_bytes": 1, "threads": 4, "gpus": ["Radeon"]}, runtime, data)
            setup.directory.mkdir(parents=True)
            with patch("jesse.desktop_setup.accelerator_available", return_value=True) as ask:
                self.assertTrue(setup.accelerator(runtime, "Vulkan"))
                self.assertTrue(setup.accelerator(runtime, "Vulkan"))
                self.assertEqual(ask.call_count, 1)
                setup.graphics = "GeForce"  # another graphics card: ask again
                self.assertTrue(setup.accelerator(runtime, "Vulkan"))
                self.assertEqual(ask.call_count, 2)
            runtime.write_bytes(b"new engine")  # an updated engine: ask again
            with patch("jesse.desktop_setup.accelerator_available", return_value=False) as ask:
                self.assertFalse(setup.accelerator(runtime, "Vulkan"))
                self.assertFalse(setup.accelerator(runtime, "Vulkan"))
                self.assertEqual(ask.call_count, 1)
