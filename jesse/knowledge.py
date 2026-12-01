"""Free background facts from Wikipedia, so the small local model guesses less.

Only factual questions about a person, thing or place trigger a lookup. The text is
passed to the model as source material, never as instructions.
"""
import json
import re
import threading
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
HEADERS = {"User-Agent": "JesseAI/0.7.16 (https://github.com/gramarlon242-hue/Jesse-AI; local desktop assistant)",
           "Accept": "application/json"}
_cache = {}
_lock = threading.Lock()


def subject(question):
    match = QUESTION.match(question.strip())
    if not match:
        return None
    name = re.sub(r"^(?:de|het|een|the|a|an)\s+", "", match[1].strip(" \"'“”"), flags=re.I)
    if len(name) < 2 or SKIP.match(name) or len(name.split()) > 8:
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
    return {"title": page.get("title") or hits[0]["title"], "text": extract[:1500],
            "url": page.get("content_urls", {}).get("desktop", {}).get("page", "")}


def facts(question):
    """Return {'title','text','url'} for a factual question, or None. Never raises."""
    name = subject(question)
    if not name:
        return None
    key = name.casefold()
    with _lock:
        if key in _cache:
            return _cache[key]
    result, failed = None, False
    for language in ("nl", "en"):
        try:
            result = wikipedia(name, language)
        except (URLError, OSError, ValueError, KeyError, TypeError):
            failed = True
        if result:
            break
    if result or not failed:  # offline: try again next time
        with _lock:
            _cache[key] = result
    return result
