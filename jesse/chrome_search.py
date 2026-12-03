"""One visible, app-owned Chrome session for explicit Google and YouTube searches."""
import json
import queue
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from .chrome import chrome_path
from .providers import NO_CONSOLE
from .web_targets import CHANNELS, name_key

MODES = ("google", "youtube_search", "youtube", "youtube_newest")
STAGES = {"chrome": "Chrome openen", "navigate": "Pagina in Chrome openen", "channel": "Kanaal controleren",
          "play": "Videospeler controleren", "sort": "Kanaal op nieuwste uploads sorteren", "video": "Gewone video selecteren", "consent": "Maak je keuze in het Chrome-venster. Jesse wacht even."}
ERRORS = {"consent": "Rond de keuze in Chrome af en probeer het opnieuw.",
          "changed": "De geopende pagina komt niet meer overeen met je zoekopdracht.",
          "closed": "Het Chrome-tabblad is gesloten.", "unavailable": "Chrome kon de gevraagde pagina niet laden."}


def known_handle(query):
    if re.fullmatch(r"@[\w.-]{1,60}", query):
        return query
    key = name_key(query)
    return next(("@" + handle for name, (handle, aliases) in CHANNELS.items()
                 if key in {name_key(name), *(name_key(alias) for alias in aliases)}), "")


def checked_result(mode, query, result):
    if not isinstance(result, dict) or not isinstance(result.get("url"), str):
        raise ValueError("Chrome gaf geen geldig zoekresultaat terug.")
    url = urlsplit(result["url"])
    google = mode == "google"
    host = "www.google.com" if google else "www.youtube.com"
    if url.scheme != "https" or url.netloc != host:
        raise ValueError("Het zoekresultaat verwijst naar een andere website.")
    kind = result.get("kind")
    params = parse_qs(url.query)
    field = "q" if google else "search_query"
    search_path = "/search" if google else "/results"
    if url.path == search_path and params.get(field) == [query]:
        address = f"https://{host}{search_path}?" + urlencode({field: query})
    elif not google and re.fullmatch(r"/@[\w.-]{1,60}/videos", unquote(url.path)):
        address = "https://" + host + url.path
    else:
        address = ""
    if kind == "results" and mode in ("google", "youtube_search") and url.path == search_path and address:
        message = f"De zoekresultaten voor ‘{query}’ staan open in Chrome."
    elif kind in ("no_video", "no_channel") and mode in ("youtube", "youtube_newest") and address:
        message = ("Ik kon het gevraagde kanaal niet met zekerheid herkennen." if kind == "no_channel" else
                   "Ik kon de gevraagde video niet bevestigen.") + " De resultaten staan open in Chrome."
    elif kind == "video" and mode in ("youtube", "youtube_newest", "selected") and url.path == "/watch":
        videos = params.get("v", [])
        if len(videos) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", videos[0]):
            raise ValueError("Chrome gaf geen geldige YouTube-video terug.")
        if mode == "selected" and videos[0] != query:
            raise ValueError("Chrome heeft een ander resultaat geopend dan je koos.")
        address = "https://www.youtube.com/watch?v=" + videos[0]
        title = " ".join(str(result.get("title") or query).split())[:160]
        message = f"‘{title}’ speelt af op YouTube." if result.get("playing") is True else f"‘{title}’ staat open op YouTube."
    else:
        raise ValueError("Chrome kon het gevraagde zoekresultaat niet bevestigen.")
    choices = []
    if mode == "youtube_search" and kind == "results":
        for item in (result.get("choices") or [])[:5]:
            if isinstance(item, dict) and re.fullmatch(r"[a-zA-Z0-9_-]{11}", str(item.get("id", ""))):
                label = " ".join(str(item.get("title", "")).split())[:160]
                if label:
                    choices.append({"id":item["id"], "title":label})
    return {"kind": kind, "url": address, "message": message, "choices":choices,
            "playing": kind == "video" and result.get("playing") is True, "label": title if kind == "video" else query}


class ChromeSearch:
    def __init__(self, resources):
        self.resources = resources
        self.serial = threading.Lock()
        self.lifecycle = threading.Lock()
        self.process = None
        self.closed = False

    def prepare(self, check, progress):
        if self.resources.ready("playwright"):
            return
        progress("Playwright eenmalig downloaden voor Chrome (43 MB)…")
        self.resources.start("playwright")
        last = ""
        while not self.resources.ready("playwright"):
            check()
            state, detail = self.resources.job_status("playwright")
            if state != "downloading":
                raise ValueError(detail or "Playwright kon niet worden geïnstalleerd.")
            if detail and detail != last:
                progress(detail)
                last = detail
            time.sleep(0.25)

    def connection(self):
        with self.lifecycle:
            if self.closed:
                raise ValueError("Jesse sluit de browsersessie.")
            if self.process is not None and self.process.poll() is None:
                return self.process, self.messages
            executable = self.resources.executable("playwright")
            if not executable:
                raise ValueError("Download Playwright bij Modellen om zichtbaar in Chrome te zoeken.")
            driver = Path(executable).parent
            proc = subprocess.Popen([executable, str(Path(__file__).with_name("search_chrome.cjs")), str(driver / "package")],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", creationflags=NO_CONSOLE)
            messages = queue.Queue()
            def read():
                try:
                    with proc.stdout as stream:
                        for line in stream:
                            messages.put(json.loads(line))
                except (ValueError, OSError):
                    pass
                finally:
                    messages.put(None)
            threading.Thread(target=read, daemon=True).start()
            self.process, self.messages = proc, messages
            return proc, messages

    @staticmethod
    def send(proc, data):
        proc.stdin.write(json.dumps(data) + "\n")
        proc.stdin.flush()

    def open(self, mode, query, *, play=False, check=lambda: None, progress=lambda message: None):
        query = query.strip() if isinstance(query, str) else ""
        selected = mode == "selected" and re.fullmatch(r"[a-zA-Z0-9_-]{11}", query)
        if (mode not in MODES and not selected) or not 1 <= len(query) <= 500:
            raise ValueError("Kies een zoekactie en geef een zoekterm van maximaal 500 tekens.")
        chrome = chrome_path()
        if not chrome:
            raise ValueError("Installeer Google Chrome om de zoekopdracht te openen.")
        check()
        self.prepare(check, progress)
        while not self.serial.acquire(timeout=0.15):
            check()
        proc = None
        request = uuid.uuid4().hex
        complete = False
        try:
            check()
            proc, messages = self.connection()
            self.send(proc, {"op": "search", "id": request, "mode": mode, "query": query,
                             "handle": known_handle(query), "chrome": str(chrome), "play": play is True})
            deadline = time.monotonic() + 85
            while time.monotonic() < deadline:
                check()
                try:
                    reply = messages.get(timeout=0.15)
                except queue.Empty:
                    continue
                if reply is None:
                    raise ValueError("De verbinding met het Chrome-venster is gesloten.")
                if reply.get("id") != request:
                    continue
                if reply.get("stage") in STAGES:
                    progress(STAGES[reply["stage"]])
                    check()
                    self.send(proc, {"op":"continue", "id":request, "ticket":reply["ticket"]})
                    deadline = time.monotonic() + 85
                else:
                    complete = True
                    if "error" in reply:
                        raise ValueError(ERRORS.get(reply["error"], "De zoekopdracht is onderbroken."))
                    return checked_result(mode, query, reply.get("result"))
            raise ValueError("Chrome reageerde niet op tijd op de zoekopdracht.")
        except OSError as exc:
            raise ValueError("De verbinding met de lokale Chrome-engine is onderbroken.") from exc
        finally:
            if not complete and proc and proc.poll() is None:
                try:
                    self.send(proc, {"op":"cancel", "id":request})
                except (ValueError, OSError):
                    pass
            self.serial.release()

    def close(self):
        with self.lifecycle:
            self.closed = True
            proc = self.process
        if proc:
            try:
                proc.stdin.close()
                proc.wait(timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
