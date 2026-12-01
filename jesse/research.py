"""Look things up on the web while working on a task ("de openingsuren van de bib", "het adres van ...").

Uses DuckDuckGo's plain HTML results and the text of the best pages, with the standard library only.
The language model may only use what was found here; the source address travels along.
"""
import base64
import re
from html import unescape
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36", "Accept-Language": "nl-BE,nl;q=0.9,en;q=0.6"}
SKIP_HOSTS = ("duckduckgo.com", "facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com", "youtube.com",
              "pinterest.com", "linkedin.com")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b")
NEEDS_LOOKUP = re.compile(
    r"\b(?:openingsuren|openingstijden|uren|open(?:en)?\b|gesloten|adres|telefoonnummer|nummer|e-?mailadres|prijs|prijzen|"
    r"kost|kosten|tarief|weer|weersverwachting|datum|wanneer|hoe laat|hoeveel|recept|route|uitslag|score|nieuws|"
    r"informatie|info|details|programma|dienstregeling|vertrek|aankomst|zoek op|opzoeken|opzoekt|feiten|wat is|wie is)\b", re.I)


def fetch(url, timeout=8, limit=1_500_000):
    with urlopen(Request(url, headers=HEADERS), timeout=timeout) as response:
        kind = response.headers.get("Content-Type", "")
        if "html" not in kind and "text" not in kind:
            raise URLError("not a web page")
        return response.read(limit).decode(response.headers.get_content_charset() or "utf-8", "ignore")


def results(html):
    """Organic results from a DuckDuckGo HTML page: [{title, url, snippet}], adverts left out."""
    found = []
    for block in re.split(r'<div class="result[ "]', html)[1:]:
        if "result--ad" in block[:200] or 'class="badge--ad"' in block:
            continue
        link = re.search(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        address = unescape(link[1])
        if "uddg=" in address:
            address = parse_qs(urlsplit(address).query).get("uddg", [address])[0]
        if address.startswith("//"):
            address = "https:" + address
        host = urlsplit(address).hostname or ""
        if not address.startswith(("http://", "https://")) or host.endswith(SKIP_HOSTS) or "/y.js" in address:
            continue
        snippet = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', block, re.S)
        found.append({"title": plain(link[2]), "url": address, "snippet": plain(snippet[1]) if snippet else ""})
    return found


def bing_results(html):
    """Organic results from a Bing page: [{title, url, snippet}] (Bing wraps addresses in a redirect)."""
    found = []
    for block in re.findall(r'<li class="b_algo"(.*?)</li>', html, re.S):
        link = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        address = unescape(link[1])
        wrapped = parse_qs(urlsplit(address).query).get("u", [""])[0] if "bing.com/ck/" in address else ""
        if wrapped.startswith("a1"):
            try:
                encoded = wrapped[2:]
                address = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8")
            except ValueError:
                continue
        host = urlsplit(address).hostname or ""
        if not address.startswith(("http://", "https://")) or host.endswith(SKIP_HOSTS + ("bing.com", "microsoft.com")):
            continue
        snippet = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        found.append({"title": plain(link[2]), "url": address, "snippet": plain(snippet[1]) if snippet else ""})
    return found


def plain(fragment):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


class TextOnly(HTMLParser):
    HIDDEN = {"script", "style", "noscript", "svg", "head", "template", "iframe"}
    BLOCKS = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "section", "article", "table", "dd", "dt"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.HIDDEN and self.hidden:
            self.hidden -= 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data)


def page_text(html, limit=6000):
    parser = TextOnly()
    try:
        parser.feed(html)
    except (AssertionError, ValueError):
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(parser.parts))
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text[:limit]


ENGINES = (
    ("https://html.duckduckgo.com/html/?", {"kl": "be-nl"}, results),
    ("https://www.bing.com/search?", {"setlang": "nl", "cc": "BE"}, bing_results),
)


def search(query, fetcher=None):
    """Results from the first search engine that answers; a second engine covers a refusal or empty page."""
    fetcher = fetcher or fetch
    for base, extra, parse in ENGINES:
        try:
            found = parse(fetcher(base + urlencode({"q": query, **extra})))
        except (URLError, OSError, ValueError):
            continue
        if found:
            return found
    return []


def gather(query, fetcher=None, pages=2):
    """Search and read the best pages: {"query", "sources": [{title, url, snippet, text}]}."""
    fetcher = fetcher or fetch
    found = search(query, fetcher)[:6]
    for source in found[:pages]:
        try:
            source["text"] = page_text(fetcher(source["url"]))
        except (URLError, OSError, ValueError):
            source["text"] = ""
    return {"query": query, "sources": found}


def emails_in(found):
    """E-mail addresses on the pages and snippets, most frequent first (for "de bib", "de school", ...)."""
    counts = {}
    for source in found.get("sources", []):
        for address in EMAIL.findall(source.get("snippet", "") + "\n" + source.get("text", "")):
            address = address.strip(".").casefold()
            if not re.search(r"\.(?:png|jpe?g|gif|svg|webp)$", address) and not address.startswith(("noreply", "no-reply")):
                counts[address] = counts.get(address, 0) + 1
    return [address for address, _ in sorted(counts.items(), key=lambda item: -item[1])]


def material(found, limit=3500):
    """Compact text for the language model: snippets plus the start of the page texts, with their sources."""
    pieces = []
    for number, source in enumerate(found.get("sources", [])[:5], 1):
        piece = f"[{number}] {source['title']} ({source['url']})\n{source.get('snippet', '')}"
        if source.get("text"):
            piece += "\n" + source["text"][:1200]
        pieces.append(piece)
    return "\n\n".join(pieces)[:limit]


def pause(seconds):
    import time
    time.sleep(seconds)


def via_browser(query, open_page, automate, check, wait=12):
    """Search in the user's own Chrome and read the results from the screen.

    Used when the plain search engines give nothing (some networks are treated as automated visitors).
    """
    import time
    address = "https://www.google.com/search?" + urlencode({"q": query, "hl": "nl"})
    open_page(address)
    deadline = time.monotonic() + wait
    words = [word for word in re.findall(r"\w+", query.casefold()) if len(word) >= 4][:3]
    while time.monotonic() < deadline:
        check()
        windows = automate({"action": "windows"}).get("windows", [])
        window = next((row for row in windows if row.get("active") and "google" in row["title"].casefold()
                       and all(word in row["title"].casefold() for word in words)), None)
        if window:
            pause(1.0)  # let the results finish rendering
            text = str(automate({"action": "read", "window": window["id"]}).get("text") or "")
            if text.strip():
                return {"query": query, "sources": [{"title": "Google: " + query, "url": address, "snippet": "",
                                                     "text": text[:6000]}], "window": window}
            return {"query": query, "sources": []}
        pause(0.5)
    return {"query": query, "sources": []}
