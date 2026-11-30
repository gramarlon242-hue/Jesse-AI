"""Turn an unknown name ("open mrbeast") into the real destination instead of a search page.

Order: a destination Jesse learned earlier, then the local language model's best guess
(only used once the address really answers), then the first search result.
"""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from .web_targets import name_key

RESOLVER = """You find the single best web address for something a user wants to open on their PC.
Reply with one JSON object: {"url": "https://...", "label": "short display name"}.
Rules:
- Prefer the official website of a brand, service, game, school tool or shop.
- For a YouTuber, streamer or online creator, use their YouTube channel: https://www.youtube.com/@Handle
- For a TV show, film, song or artist without an own site, return {}.
- Only use addresses you are confident exist. When unsure, return {}.
Examples:
"mrbeast" -> {"url": "https://www.youtube.com/@MrBeast", "label": "MrBeast op YouTube"}
"brawl stars" -> {"url": "https://supercell.com/en/games/brawlstars/", "label": "Brawl Stars"}
"magister" -> {"url": "https://magister.net/", "label": "Magister"}
"ah" -> {"url": "https://www.ah.nl/", "label": "Albert Heijn"}
"iets raars dat je niet kent" -> {}"""

ACCEPTED = {401, 403, 405, 429, 503}  # the site exists but blocks automated checks
FILLER = {"mijn", "m'n", "de", "het", "een", "van", "voor", "op", "the", "my", "site", "website", "app", "pagina",
          "officiele", "officiële", "official", "online", "nl", "be", "com", "www"}


def words(name):
    return [w for w in re.findall(r"\w+", name.casefold()) if len(w) >= 2 and w not in FILLER]


def related(name, *texts):
    """The guess must be about what the user asked for, e.g. not ah.nl for "mijn bank"."""
    wanted = words(name)
    if not wanted:
        return False
    haystack = " ".join(texts).casefold()
    squashed = re.sub(r"[^\w]", "", haystack)
    return "".join(wanted) in squashed or any(len(w) >= 3 and w in haystack for w in wanted)


def learned_key(name):
    return "learned-site:" + name_key(name)


def remembered(store, name):
    rows = store.query("SELECT value FROM settings WHERE key=?", learned_key(name))
    if rows:
        try:
            info = json.loads(rows[0]["value"])
            return "website", info["label"], info["url"]
        except (ValueError, KeyError, TypeError):
            return None
    return None


def remember(store, name, label, url):
    store.write("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", learned_key(name),
                json.dumps({"label": label, "url": url}, ensure_ascii=False))


def safe_url(url):
    if not isinstance(url, str) or len(url) > 300:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = parts.hostname or ""
    if (parts.scheme not in ("https", "http") or parts.username or parts.password or "." not in host
            or not re.fullmatch(r"[a-z0-9.-]+", host) or re.fullmatch(r"[\d.]+", host)
            or host in ("localhost",) or host.endswith((".local", ".internal", ".lan"))):
        return None
    return url.strip()


def reachable(url, name="", timeout=5):
    """True when the address answers like a real page that is about `name`.

    YouTube returns 404 for unknown handles; a page that never mentions the name is a wrong guess.
    """
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JesseAI",
                                    "Accept-Language": "nl,en;q=0.8"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status >= 400:
                return False
            page = response.read(300_000).decode("utf-8", "ignore")
            return not name or related(name, response.geturl(), page)
    except HTTPError as exc:
        return exc.code in ACCEPTED and (not name or related(name, url))
    except (URLError, OSError, ValueError):
        return False


def best_result(name):
    """DuckDuckGo's backslash search jumps straight to the first result, like "I'm feeling lucky"."""
    return "lucky", name, "https://duckduckgo.com/?q=" + quote("\\" + name)


def proposal(raw):
    try:
        fields = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(fields, dict):
        return None
    url = safe_url(fields.get("url"))
    label = fields.get("label")
    if not url:
        return None
    if not isinstance(label, str) or not label.strip() or len(label) > 80:
        label = urlsplit(url).hostname.removeprefix("www.")
    return label.strip(), url


def resolve(store, name, ask=None, check=None):
    """ask(name) returns the model's raw JSON or None; check(url) confirms the address exists."""
    if found := remembered(store, name):
        return found
    if ask:
        guess = proposal(ask(name))
        if guess and related(name, *guess) and (check or reachable)(guess[1], name):
            remember(store, name, *guess)
            return "website", *guess
    return best_result(name)
