"""On a real Windows runner: read an e-mail-like page in Google Chrome and start an installed app.

1. A local inbox page opens in Chrome. Jesse inspects it through UI Automation, clicks the message row
   ("Afspraak vrijdag"), waits for the message page and reads its text.
2. The installed-app index is built from the Start menu; Notepad is found and started from it.
"""
import functools
import http.server
import subprocess
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jesse import installed
from jesse.chrome import open_chrome
from jesse.computer import automate

INBOX = """<!doctype html><html lang="nl"><head><meta charset="utf-8"><title>Postvak IN - Jesse test</title></head>
<body><h1>Postvak IN</h1>
<table role="grid" aria-label="Berichten">
<tr role="row" tabindex="0" onclick="location.href='mail1.html'"><td>Bol.com</td><td>Je bestelling is onderweg</td><td>10:24</td></tr>
<tr role="row" tabindex="0" onclick="location.href='mail2.html'"><td>Jan Peeters</td><td>Afspraak vrijdag</td><td>gisteren</td></tr>
</table></body></html>"""
MAIL = """<!doctype html><html lang="nl"><head><meta charset="utf-8"><title>Afspraak vrijdag - Jesse test</title></head>
<body><h1>Afspraak vrijdag</h1><p>Van: Jan Peeters</p>
<p>Hoi! Kunnen we vrijdag om 15 uur afspreken bij het station?</p></body></html>"""


def wait_for(title_part, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        windows = automate({"action": "windows"})["windows"]
        found = next((row for row in windows if title_part.casefold() in row["title"].casefold()), None)
        if found:
            return found
        time.sleep(0.5)
    raise AssertionError(f"No window with {title_part!r}: {[row['title'] for row in windows]}")


def chrome_reading():
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        (folder / "inbox.html").write_text(INBOX, encoding="utf-8")
        (folder / "mail2.html").write_text(MAIL, encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            open_chrome(f"http://127.0.0.1:{server.server_address[1]}/inbox.html")
            inbox = wait_for("Postvak IN - Jesse test")
            row = None
            for _ in range(30):  # Chrome builds its accessibility tree once UI Automation asks for it
                controls = automate({"action": "inspect", "window": inbox["id"]})["controls"]
                row = next((c for c in controls if "afspraak vrijdag" in c["label"].casefold() and c.get("click")), None)
                if row:
                    break
                time.sleep(1)
            print("Chrome controls:", [(c["type"], c["label"][:50]) for c in controls[:20]], flush=True)
            assert row, "The message row was not visible to UI Automation"
            result = automate({"action": "click", "window": inbox["id"], "element": row["id"], "label": row["label"],
                               "cursor": True})
            assert result.get("done"), result
            message = wait_for("Afspraak vrijdag - Jesse test")
            text = automate({"action": "read", "window": message["id"]})["text"]
            print("Read text:", text[:300].replace("\n", " | "), flush=True)
            assert "bij het station" in text, text[:500]
        finally:
            server.shutdown()
            subprocess.run(["taskkill", "/IM", "chrome.exe", "/F"], capture_output=True)


def installed_apps():
    entries = installed.index(refresh=True)
    print(f"Installed entries: {len(entries)}; sample: {[entry.name for entry in entries[:25]]}", flush=True)
    assert entries, "The Start menu index is empty"
    notepad = installed.find("notepad", entries) or installed.find("kladblok", entries)
    assert notepad, "Notepad is not in the index"
    print("Starting:", notepad, flush=True)
    installed.launch(notepad)
    try:
        wait_for("Notepad", timeout=30)
    finally:
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)


if __name__ == "__main__":
    chrome_reading()
    print("Chrome: inbox inspected, message row clicked, message text read", flush=True)
    installed_apps()
    print("Installed apps: index built and Notepad started from it", flush=True)
