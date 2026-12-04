"""Free background facts from Wikipedia, so the small local model guesses less.

Only factual questions about a person, thing or place trigger a lookup. The text is
passed to the model as source material, never as instructions.
"""
import json
import re
import threading
import time
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

QUESTION = re.compile(
    r"^(?:(?:en |maar |weet je |zeg eens |vertel (?:me )?(?:eens )?)?"
    r"(?:wie (?:is|was|zijn|waren)|wat (?:is|was|zijn|waren|weet je over)|waar (?:ligt|is|komt)|"
    r"wanneer (?:is|was|werd|begon|stierf)|hoe oud is|hoe groot is|hoeveel inwoners heeft|"
    r"vertel (?:me |eens |me eens )?(?:iets |alles |meer )?over|"
    r"who (?:is|was)|what (?:is|was|are)|where is|tell me about))\s+(.{2,80}?)\s*[?.!]*$", re.I)
SKIP = re.compile(r"^(?:je|jij|jouw|ik|mij|mijn|het weer|de tijd|de datum|dat|dit|het|er|er aan de hand|"
                  r"\d[\d\s+\-*/x×:.,]*)$", re.I)
HEADERS = {"User-Agent": "JesseAI/0.7.17 (https://github.com/gramarlon242-hue/Jesse-AI; local desktop assistant)",
           "Accept": "application/json"}
_cache = {}
_lock = threading.Lock()
_pending = {}
MAX_LOOKUPS = 2
MAX_CACHE = 128


def subject(question):
    match = QUESTION.match(question.strip())
    if not match:
        return None
    name = re.sub(r"^(?:de|het|een|the|a|an)\s+", "", match[1].strip(" \"'“”"), flags=re.I)
    if len(name) < 2 or SKIP.match(name) or len(name.split()) > 8:
        return None
    if re.search(r'\b(?:mijn|jouw|je|jij|onze|vorige|hierboven|my|your|our|previous)\b', name, re.I):
        return None
    return name


def fetch(url, timeout):
    with urlopen(Request(url, headers=HEADERS), timeout=timeout) as response:
        return json.load(response)


def wikipedia(name, language, timeout=4):
    base = f"https://{language}.wikipedia.org"
    found = fetch(f"{base}/w/api.php?" + urlencode({
        "action": "query", "list": "search", "srsearch": name, "srlimit": 1, "format": "json",
    }), timeout)
    hits = found.get("query", {}).get("search", [])
    if not hits:
        return None
    page = fetch(f"{base}/api/rest_v1/page/summary/" + quote(hits[0]["title"].replace(" ", "_"), safe=""), timeout)
    extract = (page.get("extract") or "").strip()
    if not extract or page.get("type") == "disambiguation":
        return None
    return {"title": page.get("title") or hits[0]["title"], "text": brief(extract),
            "url": page.get("content_urls", {}).get("desktop", {}).get("page", "")}



def brief(extract, limit=800):
    """The summary's opening sentences. Every extra word costs reading time on a processor before Jesse answers."""
    if len(extract) <= limit:
        return extract
    cut = extract[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end >= limit // 3 else cut.rsplit(" ", 1)[0] + "…"

def _lookup(name, key, ready):
    result = None
    try:
        for language in ('nl', 'en'):
            try:
                result = wikipedia(name, language)
            except (URLError, OSError, ValueError, KeyError, TypeError):
                pass
            if result:
                break
    finally:
        with _lock:
            if len(_cache) >= MAX_CACHE:
                _cache.pop(next(iter(_cache)))
            _cache[key] = (time.monotonic() + (1800 if result else 30), result)
            _pending.pop(key, None)
            ready.set()


def facts(question, wait=0.8):
    """Optional enrichment, bounded in time and concurrency; explicit research is separate."""
    name = subject(question)
    if not name:
        return None
    key = name.casefold()
    with _lock:
        cached = _cache.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        ready = _pending.get(key)
        if ready is None:
            if len(_pending) >= MAX_LOOKUPS:
                return None
            ready = _pending[key] = threading.Event()
            threading.Thread(target=_lookup, args=(name, key, ready), name='jesse-facts', daemon=True).start()
    ready.wait(max(0, wait))
    with _lock:
        cached = _cache.get(key)
        return cached[1] if cached and cached[0] > time.monotonic() else None
