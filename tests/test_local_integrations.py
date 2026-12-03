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
from jesse.chrome_search import ChromeSearch, checked_result, known_handle
from jesse.desktop_setup import ASSISTANT, DETAILED, DesktopSetup, EXPERT, SMART
from jesse.semantic import SemanticMemory
from jesse.engine import previous_video_choice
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
        for address in ("https://www.google.com/search?q=andere",
                        "https://www.google.com.example.org/search?q=fiets", None):
            with self.assertRaises(ValueError):
                checked_result("google", "fiets", {"kind":"results", "url":address})
        result = checked_result("google", "fiets", {"kind":"results", "url":"https://www.google.com/search?q=fiets&extra=x"})
        self.assertEqual(result["url"], "https://www.google.com/search?q=fiets")
        with self.assertRaises(ValueError):
            checked_result("youtube_search", "fiets", {"kind":"video","url":"https://www.youtube.com/watch?v=abcdefghijk"})
        self.assertEqual(known_handle("Mr Beast"), "@MrBeast")

    def test_first_browser_search_prepares_pack_and_reports_interruption(self):
        resources = Mock()
        session = ChromeSearch(resources)
        resources.ready.side_effect = [False,False,True]
        resources.job_status.return_value = ("downloading","42%")
        report = Mock()
        with patch("jesse.chrome_search.time.sleep"):
            session.prepare(lambda: None, report)
        resources.start.assert_called_once_with("playwright")
        report.assert_called_with("42%")
        resources.ready.side_effect = [False,False]
        resources.job_status.return_value = ("available","Download gepauzeerd.")
        with self.assertRaisesRegex(ValueError, "gepauzeerd"):
            session.prepare(lambda: None, report)

    def test_chat_and_sequence_share_visible_browser_and_record_verified_destination(self):
        with TemporaryDirectory() as temp, App(0, Path(temp), None) as app:
            engine = app.engine
            result = {"message":"Gekozen video staat open.", "url":"https://www.youtube.com/watch?v=abcdefghijk",
                      "label":"Gekozen video","kind":"video","playing":True}
            engine.chrome_search = Mock()
            engine.chrome_search.open.return_value = result
            job = {"id":"test","stopped":False,"paused":False,"conversation":"c"}
            event = Mock()
            with patch.object(engine.resources, "ready", return_value=True), patch("jesse.engine.perform") as legacy, \
                    patch("jesse.engine.play_video") as lookup:
                reply, _ = engine.desktop_plan(job, ("youtube_play","MrBeast","newest"), event)
                self.assertEqual(reply, result["message"])
                self.assertEqual(engine.chrome_search.open.call_args.args, ("youtube_newest","MrBeast"))
                event.assert_any_call("browser-context", {"label":result["label"], "url":result["url"]})
                engine.desktop_plan(job, ("sequence", "Zoeken", [("web_search","trein","unused"),
                                    ("youtube_search","fiets","unused")]), event)
                self.assertEqual([call.args[0] for call in engine.chrome_search.open.call_args_list],
                                 ["youtube_newest","google","youtube_search"])
                legacy.assert_not_called()
                lookup.assert_not_called()

    def test_video_followup_uses_last_confirmed_list_in_this_conversation(self):
        with TemporaryDirectory() as temp:
            store = Store(Path(temp) / "db")
            store.submit("first", "a", "zoek op youtube naar fietsen", "computer")
            store.event("first", "browser-context", {"label":"fietsen", "url":"https://www.youtube.com/results",
                "choices":[{"title":"Voorjaarsrit","id":"11111111111"}, {"title":"Zomerrit","id":"22222222222"}]})
            store.finish("first", "a", "Twee video's", None)
            self.assertEqual(previous_video_choice(store,"a","speel de tweede video af"),
                             ("video_choice","Zomerrit","22222222222"))
            self.assertEqual(previous_video_choice(store,"b","speel de tweede video af")[0], "ask")
            self.assertIsNone(previous_video_choice(store,"a","speel de tweede video niet af"))
            store.submit("next", "a", "open gmail", "computer")
            store.event("next", "browser-context", {"url":"https://mail.google.com/", "label":"Gmail"})
            store.finish("next", "a", "Gmail staat open.", None)
            self.assertEqual(previous_video_choice(store,"a","open de tweede video")[0], "ask")

    def test_cached_chat_starts_before_upgrade_and_explicit_choice_stays_exact(self):
        with TemporaryDirectory() as folder, patch.object(DesktopSetup, "install"):
            data = Path(folder)
            binary = data / "test-engine"
            binary.touch()
            setup = DesktopSetup({"ram_bytes": 1, "threads": 2}, binary, data)
            setup.preferred = setup.model = SMART
            calls = []
            with patch("jesse.desktop_setup.verified_file", side_effect=lambda path, model: model is ASSISTANT), \
                    patch.object(setup, "launch", side_effect=lambda *args: calls.append(("start", setup.model)) or True), \
                    patch.object(setup, "fetch_quietly", side_effect=lambda model, target: calls.append(("upgrade", model))):
                setup.run()
                setup.upgrade.join(5)
            self.assertEqual(calls, [("start", ASSISTANT), ("upgrade", SMART)])
            setup = DesktopSetup({"ram_bytes":1,"threads":2}, binary, data, choice=DETAILED)
            with patch("jesse.desktop_setup.verified_file", return_value=True) as verify, \
                    patch.object(setup, "launch", return_value=True):
                setup.run()
            verify.assert_called_once_with(setup.directory / DETAILED.filename, DETAILED)

    def test_training_examples_survive_restarts_and_changes_without_modifying_running_snapshot(self):
        with TemporaryDirectory() as folder:
            data = Path(folder)
            trainer = Trainer(data, Mock())
            trainer.folder.mkdir()
            previous = {"vraag":"Dag?", "antwoord":"Hallo"}
            snapshot = trainer.folder / "voorbeelden.json"
            snapshot.write_text(json.dumps([previous]), encoding="utf-8")
            self.assertEqual(trainer.examples(), [previous])
            revised = {"vraag":"dag?", "antwoord":"Goedemorgen"}
            self.assertEqual(trainer.edit_example("save", revised), [revised])
            next_session = Trainer(data, Mock())
            self.assertEqual(next_session.examples(), [revised])
            self.assertEqual(next_session.edit_example("remove", revised), [])
            self.assertEqual(next_session.examples(), [])
            self.assertEqual(json.loads(snapshot.read_text(encoding="utf-8")), [previous])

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
    def test_exact_identifier_searches_later_pages_before_spending_the_chat_budget(self):
        with TemporaryDirectory() as temp:
            store = Store(Path(temp) / "db")
            store.write("INSERT INTO conversations VALUES('a','Project','2026')")
            pages = [{"label": f"Pagina {n}", "text":"Dezelfde inleiding."} for n in range(1, 13)]
            pages[-1]["text"] = "Een lange passage. " * 120 + "De factuur is PX-7305."
            store.write("INSERT INTO messages(conversation,role,text,artifact) VALUES('a','user','Zie bijlage','file')")
            store.write("INSERT INTO document_inputs VALUES('file','Plan.pdf',?)", json.dumps({"sections":pages}))
            store.write("INSERT INTO messages(conversation,role,text) VALUES('a','user','vraag')")
            memory = SemanticMemory(store, Mock())
            memory.embed = Mock(return_value=struct.pack("ff", 1, 0))
            results = memory.search("Wat is PX-7305?", conversation="a", chat=True)
            self.assertEqual(results[0]["source"], "Plan.pdf · Pagina 12")
            self.assertIn("PX-7305", results[0]["text"])
            self.assertLessEqual(memory.embed.call_count, 4)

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
            memory.embed.assert_not_called()
            store.write("UPDATE notes SET text='revised' WHERE id=?", note)
            self.assertFalse(store.query("SELECT digest FROM semantic_vectors WHERE note=?", note))
            store.write("DELETE FROM conversations WHERE id='one'")
            self.assertFalse(store.query("SELECT digest FROM semantic_vectors"))
