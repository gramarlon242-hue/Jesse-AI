"""Look things up on the web while working on a task ("de openingsuren van de bib", "het adres van ...").

Uses DuckDuckGo's plain HTML results and the text of the best pages, with the standard library only.
The language model may only use what was found here; the source address travels along.
"""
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


def search(query, fetcher=fetch):
    try:
        html = fetcher("https://html.duckduckgo.com/html/?" + urlencode({"q": query, "kl": "be-nl"}))
    except (URLError, OSError, ValueError):
        return []
    return results(html)


def gather(query, fetcher=fetch, pages=2):
    """Search and read the best pages: {"query", "sources": [{title, url, snippet, text}]}."""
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
