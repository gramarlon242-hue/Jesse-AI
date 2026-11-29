from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

from jesse.__main__ import App
from jesse.computer import parse_command


class AppIntegrations(TestCase):
    def test_catalogue_and_saved_server_use_the_windows_launch_path(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.desktop = True
            app.launcher = "JesseAI.exe"
            thread = Thread(target=app.serve_forever, daemon=True)
            thread.start()

            def request(body=None):
                req = Request(app.origin + "/api/apps", headers={
                    "X-Jesse-Token": app.token, "Content-Type": "application/json",
                }, data=json.dumps(body).encode() if body is not None else None)
                with urlopen(req, timeout=2) as response:
                    return json.load(response)

            try:
                self.assertEqual(len(request()), 9)
                with patch("jesse.apps.subprocess.Popen") as browser:
                    request({"id": "openhiggsfield"})
                    self.assertEqual(browser.call_args.args[0][1:3], ["--browse", "https://openhiggsfield.ai/"])
                with self.assertRaises(HTTPError) as failure:
                    request({"id": "caldiy", "action": "configure", "address": "file:///C:/data"})
                self.assertEqual(failure.exception.code, 400)
                request({"id": "caldiy", "action": "configure", "address": "http://localhost:3000"})
                self.assertEqual(next(app for app in request() if app["id"] == "caldiy")["address"],
                                 "http://localhost:3000")
                with patch("jesse.apps.os.startfile", create=True) as shell:
                    request({"id": "caldiy"})
                    shell.assert_called_once_with("http://localhost:3000")
                request({"id": "caldiy", "action": "configure", "address": ""})
                self.assertEqual(next(app for app in request() if app["id"] == "caldiy")["address"], "")
            finally:
                app.shutdown()
                thread.join()

    def test_original_spellings_route_directly_to_catalogue_entries(self):
        for prompt, key in (("open higgsfield", "openhiggsfield"), ("open openwisper", "openwhispr"),
                            ("open chatwood", "chatwoot"), ("open cal.diy", "caldiy")):
            action = parse_command(prompt)
            self.assertIsNotNone(action)
            self.assertEqual((action[0], action[2]), ("app", key))


class AppInstallTests(TestCase):
    def test_batch_skips_existing_apps_and_continues_after_an_install_error(self):
        from jesse.app_installs import AppInstallations
        import subprocess

        with TemporaryDirectory() as folder:
            installer = AppInstallations(Path(folder))
            def step(key):
                if key == "openwhispr":
                    raise subprocess.CalledProcessError(5, "winget")
            with patch("jesse.app_installs.shortcuts", return_value={"voicestudio": Path("VoiceStudio.lnk")}), \
                    patch.object(installer, "install", side_effect=step) as install:
                installer.run(("voicestudio", "appflowy", "openwhispr", "cap"))
            self.assertEqual([call.args[0] for call in install.call_args_list], ["appflowy", "openwhispr", "cap"])
            self.assertEqual(installer.status()["jobs"]["openwhispr"]["state"], "failed")
            self.assertEqual(installer.status()["jobs"]["cap"]["state"], "done")
            self.assertFalse(installer.status()["running"])

    def test_manager_uses_fixed_winget_id(self):
        from jesse.app_installs import AppInstallations

        with TemporaryDirectory() as folder, patch("jesse.app_installs.shutil.which", return_value="winget.exe"), \
                patch("jesse.app_installs.subprocess.run") as run:
            AppInstallations(Path(folder)).install("cap")
        command = run.call_args.args[0]
        self.assertEqual(command[:7], ["winget.exe", "install", "--exact", "--id", "CapSoftware.Cap",
                                       "--source", "winget"])
        self.assertIn("--no-upgrade", command)
