"""Find the exact YouTube video to play ("een video van MrBeast", "het nieuwste filmpje van IShowSpeed").

Reads YouTube's public pages with the standard library and returns a watch address, so Chrome starts
the video right away instead of showing a list. Any failure returns None and the caller falls back to
the search results or the channel page.
"""
import json
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0 Safari/537.36",
    "Accept-Language": "nl,en;q=0.8",
    # Declines the optional cookies so European visitors get the page instead of the consent screen.
    "Cookie": "SOCS=CAI",
}
VIDEOS_ONLY = "EgIQAQ%3D%3D"  # search filter: type = video (no channels, playlists or Shorts shelves)
VIDEO_ID = r"[\w-]{11}"


def page(url, timeout=8, attempts=2):
    for attempt in range(attempts):
        try:
            with urlopen(Request(url, headers=HEADERS), timeout=timeout) as response:
                if "consent." in response.geturl():
                    raise URLError("consent page")
                return response.read(4_000_000).decode("utf-8", "ignore")
        except (URLError, OSError):
            if attempt == attempts - 1:
                raise


def text(raw):
    try:
        return json.loads(f'"{raw}"')
    except ValueError:
        return raw


def search_results(html):
    """Regular videos from a results page, in order: (video id, title, channel handle or '').

    YouTube serves two layouts (videoRenderer and the newer lockupViewModel); both are understood.
    """
    found = classic_results(html)
    if found:
        return found
    starts = [match.end() for match in re.finditer(r'"lockupViewModel":\{', html)]
    for start, end in zip(starts, [*starts[1:], len(html)]):
        chunk = html[start:min(end, start + 40000)]
        kind = re.search(r'"contentType":"(LOCKUP_CONTENT_TYPE_\w+)"', chunk)
        ident = re.search(rf'"contentId":"({VIDEO_ID})"', chunk)
        if not kind or kind[1] != "LOCKUP_CONTENT_TYPE_VIDEO" or not ident or '"/shorts/' in chunk:
            continue
        title = re.search(r'"lockupMetadataViewModel":\{"title":\{"content":"((?:[^"\\]|\\.)*)"', chunk)
        handle = re.search(r'"canonicalBaseUrl":"(/@[^"]+)"', chunk)
        found.append((ident[1], text(title[1]) if title else "", handle[1] if handle else ""))
    return found


def classic_results(html):
    found = []
    for match in re.finditer(rf'"videoRenderer":\{{"videoId":"({VIDEO_ID})"', html):
        chunk = html[match.end():match.end() + 6000]
        if '"/shorts/' in chunk[:1500]:
            continue
        title = re.search(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', chunk)
        handle = re.search(r'"canonicalBaseUrl":"(/@[^"]+)"', chunk)
        found.append((match[1], text(title[1]) if title else "", handle[1] if handle else ""))
    return found


def channel_videos(html):
    """Videos from a channel's Videos tab, newest first: (video id, title)."""
    found = []
    starts = [match.end() for match in re.finditer(r'"lockupViewModel":\{', html)]
    for start, end in zip(starts, [*starts[1:], len(html)]):
        chunk = html[start:min(end, start + 40000)]  # one item runs up to the next one
        kind = re.search(r'"contentType":"(LOCKUP_CONTENT_TYPE_\w+)"', chunk)
        ident = re.search(rf'"contentId":"({VIDEO_ID})"', chunk)
        if not kind or kind[1] != "LOCKUP_CONTENT_TYPE_VIDEO" or not ident:
            continue
        title = re.search(r'"lockupMetadataViewModel":\{"title":\{"content":"((?:[^"\\]|\\.)*)"', chunk)
        found.append((ident[1], text(title[1]) if title else ""))
    return found


def watch(video, title, fallback):
    label = title or fallback
    return "website", label[:120], f"https://www.youtube.com/watch?v={video}"


def find_video(query, newest=False, channel=None, fetch=page):
    """("website", title, watch url) for the best match, or None. channel: a known '@Handle'."""
    try:
        if newest:
            handle = channel
            if not handle:
                results = search_results(fetch("https://www.youtube.com/results?" + urlencode({"search_query": query})
                                               + "&sp=" + VIDEOS_ONLY))
                wanted = re.sub(r"\W", "", query.casefold())
                handles = [found[2].lstrip("/") for found in results if found[2]]
                handle = next((h for h in handles if wanted and wanted in re.sub(r"\W", "", h.casefold())),
                              handles[0] if handles else None)
            if handle:
                videos = channel_videos(fetch(f"https://www.youtube.com/{handle}/videos"))
                if videos:
                    return watch(*videos[0], query)
            return None
        results = search_results(fetch("https://www.youtube.com/results?" + urlencode({"search_query": query})
                                       + "&sp=" + VIDEOS_ONLY))
        if results:
            return watch(results[0][0], results[0][1], query)
    except (URLError, OSError, ValueError):
        return None
    return None
