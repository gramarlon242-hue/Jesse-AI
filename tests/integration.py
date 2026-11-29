"""Real local integration tests against Ollama or llama.cpp."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright


class LocalApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        port = os.environ.get("JESSE_TEST_LLAMA_PORT")
        if not port and not os.environ.get("JESSE_TEST_OLLAMA"):
            raise unittest.SkipTest("Configureer een echt lokaal model via JESSE_TEST_LLAMA_PORT of JESSE_TEST_OLLAMA.")
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        command = [sys.executable, "-m", "jesse", "--no-open", "--port", "0", "--data", cls.directory.name]
        if port:
            command.extend(("--llama-port", port))
        cls.server = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        cls.addClassCleanup(cls.stop_server)
        cls.base = cls.server.stdout.readline().strip()
        with urlopen(cls.base, timeout=5) as response:
            cls.token = re.search(r'name="jesse-token" content="([^"]+)', response.read().decode())[1]
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        binary = os.environ.get("JESSE_TEST_CHROMIUM") or shutil.which("chromium")
        cls.browser = cls.playwright.chromium.launch(executable_path=binary)
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def stop_server(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            cls.server.kill()
            cls.server.wait()
        cls.server.stdout.close()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 800})
        self.addCleanup(self.page.close)
        self.page.goto(self.base)

    def api(self, path, payload=None):
        encoded = None if payload is None else json.dumps(payload).encode()
        req = Request(self.base + path, encoded, {"X-Jesse-Token": self.token, "Content-Type": "application/json"})
        with urlopen(req, timeout=8) as response:
            return json.load(response)

    def submit(self, prompt):
        self.page.locator("#prompt").fill(prompt)
        self.page.locator("#send").click()

    def test_streams_real_model_response(self):
        field = self.page.locator("#prompt")
        field.fill("What is the capital of France?")
        field.press("Shift+Enter")
        expect(field).to_have_value("What is the capital of France?\n")
        field.press_sequentially("Answer with the city name only.")
        field.press("Enter")
        expect(self.page.locator(".message.assistant .content")).to_contain_text("Paris", timeout=45000)
        expect(self.page.locator("#live")).to_contain_text("Afgerond", timeout=45000)
        task = self.api("/api/session")["tasks"][0]
        self.assertIsNone(task["tool"])
        data = self.api("/api/activity?id=" + task["id"])
        self.assertIn("delta", [event["kind"] for event in data["events"]])

    def test_chat_controls_document_view_and_download(self):
        expression = "Maak een downloadbaar document met tekst: Hallo wereld <veilig>."
        self.submit(expression)
        expect(self.page.locator("#ai-cursor")).to_be_visible(timeout=45000)
        expect(self.page.locator("#view-documents")).to_be_visible(timeout=45000)
        expect(self.page.locator("#field-documents")).to_have_value("Hallo wereld <veilig>.", timeout=10000)
        expect(self.page.locator("#view-chat")).to_be_visible(timeout=10000)
        link = self.page.get_by_role("link", name="Download HTML").first
        expect(link).to_be_visible(timeout=15000)
        with self.page.expect_download() as handle:
            link.click()
        contents = Path(handle.value.path()).read_text()
        self.assertIn("Hallo wereld &lt;veilig&gt;.", contents)
        self.page.reload()
        self.page.get_by_role("button", name=expression[:65], exact=True).click()
        expect(self.page.locator("#messages").get_by_role("link", name="Download HTML")).to_be_visible()

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg ontbreekt.")
    def test_real_wav_from_chat(self):
        self.submit("Make a voice-over with text: Hello world.")
        expect(self.page.locator("#view-audio")).to_be_visible(timeout=45000)
        link = self.page.locator("#messages").get_by_role("link", name="Download WAV")
        expect(link).to_be_visible(timeout=20000)
        with self.page.expect_download() as handle:
            link.click()
        wave = Path(handle.value.path()).read_bytes()
        self.assertEqual(wave[:4], b"RIFF")
        self.assertEqual(wave[8:12], b"WAVE")
        self.assertGreater(len(wave), 1000)

    def test_browser_and_api_reject_foreign_origin(self):
        headers = {"X-Jesse-Token": self.token, "Origin": "https://voorbeeld.invalid"}
        request = Request(self.base + "/api/session", headers=headers)
        with self.assertRaises(HTTPError) as caught:
            urlopen(request)
        self.assertEqual(caught.exception.code, 403)
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/session")
        self.assertEqual(caught.exception.code, 403)

    def test_memory_persists_and_deletes(self):
        self.page.locator('[data-view="notes"]').click()
        self.page.locator("#note").fill("Gebruik Nederlands in het Orion-project.")
        self.page.get_by_role("button", name="Notitie opslaan").click()
        expect(self.page.locator("#notes")).to_contain_text("Orion-project")
        self.page.reload()
        self.page.locator('[data-view="notes"]').click()
        expect(self.page.locator("#notes")).to_contain_text("Orion-project")
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.locator("#notes").get_by_role("button", name="Verwijderen").click()
        expect(self.page.locator("#notes")).not_to_contain_text("Orion-project")

    def test_stop_and_queue(self):
        first = self.api("/api/tasks", {"conversation": uuid.uuid4().hex,
                                      "prompt": "Write a detailed thousand word essay about typography."})["id"]
        self.api("/api/control", {"id": first, "action": "pause"})
        second = self.api("/api/tasks", {"conversation": uuid.uuid4().hex,
                                       "prompt": "Queued document", "tool": "documents"})["id"]
        self.api("/api/control", {"action": "stop"})
        deadline = time.monotonic() + 20
        for key in (first, second):
            while True:
                task = self.api("/api/activity?id=" + key)["task"]
                if task["state"] == "stopped":
                    break
                if time.monotonic() > deadline:
                    self.fail(str(task))
                time.sleep(0.1)

    @unittest.skipUnless(os.environ.get("JESSE_TEST_IMAGE"), "Configureer JESSE_TEST_IMAGE met een echt ComfyUI-checkpoint.")
    def test_real_image_from_chat(self):
        self.page.locator("#mode").select_option("fast")
        self.submit("Create an image of a red lighthouse by a calm sea.")
        expect(self.page.locator("#view-images")).to_be_visible(timeout=60000)
        expect(self.page.locator("#field-images")).to_have_value(
            re.compile(r"red lighthouse", flags=re.IGNORECASE), timeout=15000,
        )
        expect(self.page.locator("#run-images")).to_have_class(re.compile("ai-target"), timeout=15000)
        image = self.page.locator("#messages img")
        expect(image).to_be_visible(timeout=600000)
        self.assertEqual(image.evaluate("img => img.naturalWidth"), 512)
        self.assertEqual(image.evaluate("img => img.naturalHeight"), 512)
        if os.environ.get("JESSE_TEST_OLLAMA"):
            expect(self.page.locator("#messages .assistant .content")).to_contain_text(
                "Beeldcontrole:", timeout=60000,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
