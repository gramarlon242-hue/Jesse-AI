import importlib.util
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jesse.__main__ import App
from jesse.chrome import search_with_playwright
from jesse.desktop_setup import DesktopSetup, EXPERT
from jesse.semantic import SemanticMemory
from jesse.store import Store
from jesse.train_adapter import prepare_and_train
from jesse.training import Trainer, reviewed_examples


class LocalIntegrations(TestCase):
    def test_explicit_chat_model_round_trip(self):
        with TemporaryDirectory() as temp, patch.object(DesktopSetup, "install"):
            data = Path(temp)
            with App(0, data, None, local_runtime=data / "test-engine") as app:
                thread = Thread(target=app.serve_forever, daemon=True)
                thread.start()
                def select(name):
                    req = Request(app.origin + "/api/chat-model", data=json.dumps({"name": name}).encode(),
                                  headers={"Content-Type": "application/json", "X-Jesse-Token": app.token,
                                           "Origin": app.origin})
                    with urlopen(req, timeout=3) as response:
                        return response.status
                try:
                    self.assertEqual(select(EXPERT.name), 200)
                    for invalid in ("trained", "unknown", []):
                        with self.assertRaises(HTTPError) as error:
                            select(invalid)
                        self.assertEqual(error.exception.code, 400)
                finally:
                    app.shutdown()
                    thread.join(3)
            with App(0, data, None, local_runtime=data / "test-engine") as app:
                self.assertEqual(app.saved_model(), EXPERT.name)
                self.assertIs(app.setup.preferred, EXPERT)

    def test_cuda_failure_uses_next_enabled_backend_then_cpu(self):
        with TemporaryDirectory() as temp, patch.object(DesktopSetup, "install"):
            data = Path(temp)
            binary = data / "test-engine"
            binary.touch()
            setup = DesktopSetup({"ram_bytes": 1, "threads": 2}, binary, data, binary,
                                 choice=EXPERT, cuda_runtime=binary)
            with patch("jesse.desktop_setup.verified_file", return_value=True), \
                    patch("jesse.desktop_setup.accelerator_available", return_value=True), \
                    patch.object(setup, "launch", side_effect=[RuntimeError(), False, True]) as launch, \
                    patch("jesse.desktop_setup.logging.warning"):
                setup.run()
            self.assertEqual([call.args[-1] for call in launch.call_args_list], ["CUDA", "Vulkan", "CPU"])

    def test_browser_only_accepts_matching_results(self):
        resources = Mock()
        resources.executable.return_value = "driver/node.exe"
        with patch("jesse.chrome.chrome_path", return_value="chrome.exe"), patch("jesse.chrome.subprocess.run") as run:
            for address in ("https://www.google.com/search?q=andere",
                            "https://www.google.com.example.org/search?q=fiets", None):
                run.return_value.stdout = json.dumps(address)
                with self.assertRaises(ValueError):
                    search_with_playwright(resources, "google", "fiets")
            run.return_value.stdout = '"https://www.google.com/search?q=fiets&extra=ignore"'
            self.assertEqual(search_with_playwright(resources, "google", "fiets"),
                             "https://www.google.com/search?q=fiets")

    def test_training_uses_only_reviewed_examples_and_keeps_previous_adapter(self):
        with TemporaryDirectory() as temp:
            resources = Mock()
            resources.executable.return_value = "uv.exe"
            trainer = Trainer(Path(temp), resources)
            trainer.folder.mkdir()
            trainer.path.write_bytes(b"previous")
            for invalid in ([], "prompt", [{"vraag": "Hallo", "antwoord": ""}]):
                with self.assertRaises(ValueError):
                    reviewed_examples(invalid)
            with patch("jesse.training.subprocess.Popen") as launch:
                launch.return_value.poll.return_value = None
                trainer.start([{"vraag": " Hi ", "antwoord": " Hallo ", "unreviewed": "ignore"}])
                self.assertEqual(json.loads((trainer.folder / "voorbeelden.json").read_text(encoding="utf-8")),
                                 [{"vraag": "Hi", "antwoord": "Hallo"}])
                with self.assertRaisesRegex(ValueError, "loopt al"):
                    trainer.start([{"vraag": "Hi", "antwoord": "antwoord"}])
                launch.return_value.poll.return_value = 1
                self.assertTrue(trainer.status()["error"])
                self.assertEqual(trainer.path.read_bytes(), b"previous")

    def test_training_prepares_a_private_environment_and_only_trains_after_success(self):
        import subprocess
        with TemporaryDirectory() as temp:
            target = Path(temp) / "adapter.gguf"
            examples = Path(temp) / "reviewed.json"
            for backend, deps in (("cuda", "training-windows.txt"), ("cpu", "training-cpu.txt")):
                with self.subTest(backend=backend), patch("jesse.train_adapter.subprocess.run") as run, \
                        patch("jesse.train_adapter.subprocess.check_output", return_value=backend):
                    prepare_and_train("uv.exe", examples, target)
                    create, bootstrap, install, train = [call.args[0] for call in run.call_args_list]
                    self.assertEqual(create[:2], ["uv.exe", "venv"])
                    self.assertEqual(bootstrap[-1], "torch==2.14.1")
                    self.assertEqual(install[:3], ["uv.exe", "pip", "install"])
                    requirements = Path(install[-1])
                    self.assertEqual(requirements.name, deps)
                    self.assertTrue(requirements.is_file())
                    self.assertEqual(train[0], install[4])
                    self.assertEqual(train[2:], [backend, str(examples), str(target)])
                    run.reset_mock()
                    run.side_effect = [None, subprocess.CalledProcessError(1, install)]
                    with self.assertRaises(subprocess.CalledProcessError):
                        prepare_and_train("uv.exe", examples, target)
                    self.assertEqual(run.call_count, 2)

    @skipUnless(importlib.util.find_spec("sqlite_vec"), "sqlite-vec vereist voor deze integratietest")
    def test_memory_scope_excludes_other_chat_reuses_vectors_and_invalidates_edits(self):
        with TemporaryDirectory() as temp:
            store = Store(Path(temp) / "db")
            for cid in ("one", "two"):
                store.write("INSERT INTO conversations VALUES(?,?,?)", cid, cid, "2026")
                for prompt in ("past " + cid, "current " + cid):
                    store.write("INSERT INTO messages(conversation,role,text) VALUES(?,?,?)", cid, "user", prompt)
            note = store.write("INSERT INTO notes(text,updated) VALUES(?,?)", "shared note", "2026")
            memory = SemanticMemory(store, Mock())
            memory.embed = Mock(return_value=struct.pack("ff", 1, 0))
            results = memory.search("query", conversation="one", chat=True)
            self.assertEqual({row["text"] for row in results}, {"shared note", "past one"})
            memory.embed.reset_mock()
            memory.search("query", conversation="one", chat=True)
            memory.embed.assert_called_once_with("query: query")
            store.write("UPDATE notes SET text='revised' WHERE id=?", note)
            self.assertFalse(store.query("SELECT digest FROM semantic_vectors WHERE note=?", note))
            store.write("DELETE FROM conversations WHERE id='one'")
            self.assertFalse(store.query("SELECT digest FROM semantic_vectors"))
