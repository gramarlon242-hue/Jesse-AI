"""Read public web pages without running their scripts or forwarding browser state."""

import http.client
import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit


def website(value, https_only=False):
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise ValueError("Vul een geldig webadres in.")
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    if re.search(r'[\s\\<>"\x00-\x1f\x7f]', value):
        raise ValueError("Het webadres bevat ongeldige tekens.")
    parts = urlsplit(value)
    schemes = ("https",) if https_only else ("http", "https")
    if (parts.scheme not in schemes or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port not in (None, 80, 443)):
        raise ValueError("Gebruik een webadres zonder inloggegevens en met een standaardpoort.")
    return parts.geturl()


class Reader(HTMLParser):
    blocked = {"script", "style", "noscript", "svg", "template", "form"}
    breaks = {"p", "br", "div", "main", "article", "li", "h1", "h2", "h3", "section"}

    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.hidden = []
        self.parts = []
        self.title = []
        self.in_title = False
        self.link = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in self.blocked:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in self.breaks:
            self.parts.append("\n")
        if tag == "title":
            self.in_title = True
        if tag == "a":
            href = dict(attrs).get("href")
            self.link = (href, []) if href else None

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in self.breaks:
            self.parts.append("\n")
        if tag == "title":
            self.in_title = False
        if tag == "a" and self.link:
            if len(self.links) < 100:
                href, text = self.link
                try:
                    address = website(urljoin(self.url, href))
                except ValueError:
                    address = None
                caption = " ".join(" ".join(text).split())[:180]
                if address and caption and not any(link["url"] == address for link in self.links):
                    self.links.append({"label": caption, "url": address})
            self.link = None

    def handle_data(self, data):
        if not self.hidden:
            if self.in_title:
                self.title.append(data)
            else:
                self.parts.append(data)
            if self.link:
                self.link[1].append(data)


def read_page(address):
    current = website(address)
    try:
        for _ in range(5):
            parts = urlsplit(current)
            host = parts.hostname.encode("idna").decode("ascii")
            port = parts.port or (443 if parts.scheme == "https" else 80)
            answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [item[4][0] for item in answers]
            if not addresses or not all(ipaddress.ip_address(ip).is_global for ip in addresses):
                raise ValueError("De leesbrowser accepteert publieke webpagina’s.")
            connection_type = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
            connection = connection_type(host, port, timeout=12)
            # Resolve once, then connect to one of the vetted IPs while retaining TLS hostname verification.
            connection._create_connection = lambda *_: connect_public(addresses, port)
            try:
                route = parts.path or "/"
                if parts.query:
                    route += "?" + parts.query
                connection.request("GET", route, headers={
                    "User-Agent": "JesseAI/0.6 (local reader)", "Accept": "text/html,text/plain",
                    "Accept-Encoding": "identity",
                })
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                    next_url = website(urljoin(current, response.getheader("Location")))
                    if parts.scheme == "https" and urlsplit(next_url).scheme != "https":
                        raise ValueError("De website verwijst naar een onversleutelde verbinding.")
                    current = next_url
                    continue
                if response.status != 200:
                    raise ValueError(f"De website geeft HTTP-status {response.status}.")
                content_type = response.headers.get_content_type()
                if content_type not in ("text/html", "text/plain", "application/xhtml+xml"):
                    raise ValueError("Dit adres verwijst niet naar een leesbare webpagina.")
                raw = response.read(1_500_001)
                if len(raw) > 1_500_000:
                    raise ValueError("Deze pagina is te groot voor de leesbrowser.")
                try:
                    text = raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
                except LookupError:
                    text = raw.decode("utf-8", errors="replace")
                if content_type == "text/plain":
                    return {"url": current, "title": host, "text": text[:50000], "links": []}
                reader = Reader(current)
                reader.feed(text)
                lines = [" ".join(line.split()) for line in "".join(reader.parts).splitlines()]
                return {"url": current, "title": " ".join("".join(reader.title).split())[:180] or host,
                        "text": "\n".join(line for line in lines if line)[:50000], "links": reader.links}
            finally:
                connection.close()
    except (OSError, http.client.HTTPException, UnicodeError) as exc:
        raise ValueError("Jesse kon de webpagina niet ophalen.") from exc
    raise ValueError("Deze website verwijst te vaak door.")


def connect_public(addresses, port):
    for address in dict.fromkeys(addresses):
        try:
            return socket.create_connection((address, port), timeout=5)
        except OSError:
            continue
    raise OSError("Geen bereikbaar publiek adres.")
