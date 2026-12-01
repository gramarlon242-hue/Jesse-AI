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
sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # page titles can hold any character
from jesse import installed
from jesse.chrome import open_chrome, open_pdf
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


COMPOSE = """<!doctype html><html lang="nl"><head><meta charset="utf-8"><title>Nieuw bericht - Gmail test</title></head>
<body><h1>Nieuw bericht</h1>
<input id="to" aria-label="Aan-ontvangers" autocomplete="off" autofocus>
<ul id="suggestions" role="listbox" aria-label="Contacten"></ul>
<input id="subject" aria-label="Onderwerp" value="Feestje zaterdag">
<textarea aria-label="Berichttekst">Hoi Jan, zaterdag om 20 uur!</textarea>
<script>
const contacts = ["Jan Peeters jan.peeters@example.com", "Karel De Smet karel@firma.be"];
const to = document.getElementById("to"), list = document.getElementById("suggestions");
to.addEventListener("input", () => {
  list.innerHTML = "";
  contacts.filter(c => to.value && c.toLowerCase().includes(to.value.toLowerCase())).forEach(c => {
    const item = document.createElement("li");
    item.setAttribute("role", "option"); item.tabIndex = 0; item.textContent = c;
    item.onclick = () => { to.value = c.match(/\\S+@\\S+/)[0]; list.innerHTML = ""; };
    list.appendChild(item);
  });
});
document.addEventListener("keydown", e => {
  if (e.ctrlKey && e.key === "Enter") {
    document.body.innerHTML = "<p>Verzonden naar " + to.value + "</p>"; document.title = "Postvak IN - Gmail test";
  }
});
</script></body></html>"""


def compose_flow():
    """Jesse types a name in the address field, picks the contact suggestion and sends with Ctrl+Enter."""
    from jesse.mail_task import fill_recipient, send_draft, wait_for_compose
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        (folder / "compose.html").write_text(COMPOSE, encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            open_chrome(f"http://127.0.0.1:{server.server_address[1]}/compose.html")
            window = wait_for_compose(automate, lambda: None, "Gmail", seconds=45)
            assert window, "The draft window did not become active"
            address = None
            for _ in range(10):  # wait until Chrome exposes the page to UI Automation
                if any("aan-ontvangers" in c["label"].casefold() for c in automate({"action": "inspect", "window": window["id"]})["controls"]):
                    break
                time.sleep(1)
            address = fill_recipient(automate, lambda: None, window, "jan")
            controls = automate({"action": "inspect", "window": window["id"]})["controls"]
            print("Compose controls:", [(c["type"], c["label"][:40], str(c.get("value") or "")[:40]) for c in controls[:12]], flush=True)
            assert address == "jan.peeters@example.com", address
            field = next(c for c in controls if "aan-ontvangers" in c["label"].casefold())
            assert field.get("value") == "jan.peeters@example.com", field
            assert send_draft(automate, lambda: None, window, "Feestje zaterdag"), "Ctrl+Enter did not send"
            wait_for("Postvak IN - Gmail test")
        finally:
            server.shutdown()
            subprocess.run(["taskkill", "/IM", "chrome.exe", "/F"], capture_output=True)


def research_smoke():
    """Live web lookup on the runner (informational: search engines may limit automated visitors)."""
    from jesse import research
    from urllib.parse import urlencode
    for base, extra, parse in research.ENGINES:
        try:
            html = research.fetch(base + urlencode({"q": "openingsuren bibliotheek De Krook Gent", **extra}))
            print(f"{base[:35]}: {len(html)} chars, {len(parse(html))} results", flush=True)
            for marker in ("b_algo", "result__a", "anomaly", "captcha", "consent", "<h2"):
                at = html.find(marker)
                print(f"   {marker}: {html.count(marker)}x" + (f" first: {html[max(0, at - 80):at + 420]!r}" if at >= 0 else ""), flush=True)
        except Exception as exc:  # informational: which engines answer this runner
            print(f"{base[:35]}: {type(exc).__name__}: {exc}", flush=True)
    found = research.gather("openingsuren bibliotheek De Krook Gent", pages=1)
    print("Research sources:", [(source["title"][:50], source["url"][:60]) for source in found["sources"][:4]], flush=True)
    if found["sources"]:
        print("First page text:", (found["sources"][0].get("text") or "")[:200].replace("\n", " | "), flush=True)
    else:
        print("Research: no results (the search engine may have limited this runner)", flush=True)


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


def local_pdf():
    """The actual Windows Python reads a PDF and Chrome opens its local URI."""
    from jesse.document_input import read_document
    from jesse.documents import pdf
    with TemporaryDirectory() as temporary:
        path = Path(temporary) / 'Jesse document proef #1.pdf'
        path.write_bytes(pdf('De vergadering is donderdag om 14 uur.'))
        result = read_document(path, 'pdf')
        assert 'donderdag' in result['sections'][0]['text'], result
        try:
            open_pdf(path)
            window = wait_for('Jesse document proef', timeout=30)
            assert 'chrome' in window['title'].casefold(), window
            print('Local PDF parsed and opened in Chrome:', window['title'], flush=True)
        finally:
            subprocess.run(['taskkill', '/IM', 'chrome.exe', '/F'], capture_output=True)


if __name__ == "__main__":
    research_smoke()
    compose_flow()
    print("Compose: recipient typed, contact picked, sent with Ctrl+Enter", flush=True)
    chrome_reading()
    print("Chrome: inbox inspected, message row clicked, message text read", flush=True)
    local_pdf()
    installed_apps()
    print("Installed apps: index built and Notepad started from it", flush=True)
