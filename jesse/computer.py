"""Explicit desktop commands available to the local Windows application."""

import ctypes
import os
import re
import struct
import subprocess
import threading
import zlib
from ctypes import wintypes
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import spotify
from .apps import ALIASES, APPS
from .chrome import open_chrome
from .phrases import say
from .web_targets import CHANNELS, SITE_NAMES, SITES, name_key, named_site, site_action
from .windows_actions import personal_path, system_action


PROGRAMS = {
    "kladblok": ("Kladblok", "notepad.exe"),
    "notepad": ("Kladblok", "notepad.exe"),
    "rekenmachine": ("Rekenmachine", "calc.exe"),
    "calculator": ("Rekenmachine", "calc.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "verkenner": ("Verkenner", "explorer.exe"),
    "explorer": ("Verkenner", "explorer.exe"),
}
FOLDERS = {
    "bureaublad": ("Bureaublad", "shell:Desktop"),
    "desktop": ("Bureaublad", "shell:Desktop"),
    "documenten": ("Documenten", "shell:Personal"),
    "downloads": ("Downloads", "shell:Downloads"),
}
ROBLOX_GAMES = {"steal a creature": ("Steal a Creature", "107203649927250")}
ROBLOX_SEARCH_TITLES = {"create a creature": "Create a Creature"}
AUTOMATION_LOCK = threading.Lock()
BROWSER = (r"(?:google chrome|chrome|microsoft edge|edge|mozilla firefox|firefox|brave|"
           r"opera(?: gx)?|safari|vivaldi|(?:standaard)?browser)")


def browser_reference(prompt):
    match = re.fullmatch(
        r"(open|zoek)\s+(?:het|die|dat|deze)(?:\s+(?:site|website|pagina|spel))?"
        rf"\s+(?:op|via|in)\s+(?:(?:de|mijn) )?(?:google|{BROWSER})[.!?]?", prompt.strip(), re.I,
    )
    return match[1].lower() if match else None


WEB_WORDS = re.compile(r"\b(?:chrome|browser|webbrowser|website|webpagina|webversie|site|online|internet|op google|"
                       r"in google|via google|web|edge|firefox)\b", re.I)
GENERIC_CHOICES = {"mail", "email", "e-mail", "inbox", "agenda", "kalender", "cloud"}


def spoken_name(prompt):
    """The name the user said in an open/start request ("start fortnite op mijn pc" -> "fortnite")."""
    text = re.sub(r"^(?:(?:kan|kun|wil|zou) (?:je|jij)\s+)", "", tidy(prompt), flags=re.I)
    pc = r"(?:\s+(?:op|in|via|van)\s+(?:mijn|de|deze|m'n)\s+(?:pc|computer|laptop))?"
    found = (re.fullmatch(rf"(?:open|start|opstarten|launch|ga naar|speel|zet|run)\s+(?:de |het |mijn |m'n )?"
                          rf"(?:app |programma |game |het spel |spel |applicatie )?(.+?)(?:\s+(?:op|aan|af))?{pc}"
                          rf"(?:\s+(?:voor (?:me|mij)))?[.!?]*", text, re.I)
             or re.fullmatch(rf"(?:ik wil(?: graag)?|ik heb zin (?:om|in)|laten we)\s+(?:een potje |wat |even )?(.+?){pc}"
                             rf"(?:\s+(?:spelen|gamen|openen|starten|zien|kijken|bekijken|gebruiken|horen))?[.!?]*", text, re.I)
             or re.fullmatch(rf"(?:de |het |mijn )?(?:app |programma |game |spel )?(.+?){pc}\s+(?:openen|starten|opstarten|"
                             rf"spelen|aanzetten|opzetten)[.!?]*", text, re.I))
    if not found:
        return None
    name = found[1].strip(' "“”‘’')
    return None if len(name) < 2 or len(name.split()) > 5 else name


def prefer_installed(action, prompt, entries=None):
    """Prefer an installed app or game over a website when the user did not ask for the web.

    A known website becomes the app only on an exact name match; general words such as "mail"
    still ask which service is meant. Games that are not installed open their launcher.
    """
    from . import installed
    if WEB_WORDS.search(prompt):
        return action
    kind = action[0] if action else None
    local = bool(re.search(r"\b(?:app|programma|applicatie)\b", prompt, re.I))
    if kind not in (None, "website", "lookup", "unknown_target", "missing_app", "app_web") and not (
            kind == "choose_site" and local):
        return action
    if kind == "website" and "youtube.com/@" in action[2]:
        return action  # a YouTube channel lives on the web
    spoken = spoken_name(prompt)
    if not spoken or key_words(spoken) in GENERIC_CHOICES:
        return action
    if kind is None and not re.search(r"^(?:(?:kan|kun|wil|zou) (?:je|jij)\s+)?(?:start|opstarten|launch|speel|run|open)\b|"
                                      r"\b(?:starten|opstarten|spelen)[.!?]*$|^(?:ik (?:wil|heb zin)|laten we)\b", tidy(prompt), re.I):
        return action
    names = [spoken] + ([action[1]] if kind == "website" else [])
    if entries is None:
        entries = installed.index()
    strict = kind in ("website", "app_web") and not local
    entry = next((found for name in names if (found := installed.find(name, entries, minimum=95 if strict else 75))), None)
    if entry and (kind is not None or entry.kind == "game" or not re.match(r"^speel\b", tidy(prompt), re.I)):
        return "launch", entry.name, entry.launch
    if launcher := installed.launcher_for(spoken, entries):
        return "launcher", spoken[:1].upper() + spoken[1:], launcher.launch
    return action


def key_words(text):
    return re.sub(r"\s+", " ", text.casefold().strip())


def browser_destination(action):
    if action:
        kind, label, value = action
        if kind in ("website", "compose", "web_search", "roblox_search", "youtube_search", "lucky"):
            return label, value
        if kind == "roblox_game":
            return label, f"https://www.roblox.com/games/{value}"
    return None


def core_target(text):
    """Remove descriptions of a target, keeping names and quoted search text intact."""
    text = text.strip().rstrip(".!?")
    if re.search(r"\b(?:site|website|app|programma|map|folder|spel|game|kanaal)\b.*\b(?:waar|waarop|waarmee|genaamd|heet)\b", text, re.I):
        words = re.findall(r"[\w'-]+", text)
        found = []
        local = PROGRAMS if re.search(r'\bprogramma\b', text, re.I) else FOLDERS if re.search(r'\b(?:map|folder)\b', text, re.I) else {}
        for start in range(len(words)):
            for size in range(1, min(4, len(words) - start) + 1):
                candidate = " ".join(words[start:start + size])
                if candidate.casefold() in local:
                    found.append(((False, size), candidate, local[candidate.casefold()][0]))
                    continue
                action = named_site(candidate)
                if action and action[0] == "website":
                    priority = ("youtube.com/@" in action[2], size)
                    found.append((priority, candidate, action[2]))
        if found:
            priority = max(item[0] for item in found)
            best = [item for item in found if item[0] == priority]
            if len({item[2] for item in best}) == 1:
                return best[0][1]
    if text.startswith(('"', "'", '“', '‘')):
        return text.strip('"\'“”‘’')
    media = (r"video(?:tje|s)?|filmpje(?:s)?|film|clip|kanaal|muziek|liedje(?:s)?|nummer|song|"
             r"aflevering|playlist|stream")
    article = r"(?:(?:een|de|het|die|dat|zo'n|ne|nen)\s+)?"
    modifiers = r"(?:(?:nieuwste|laatste|nieuwe|recent|recente|leuk|leuke|grappig|grappige|ene|tof|toffe|goeie|goed|goede|populaire)\s+)*"
    text = re.sub(rf"^{article}{modifiers}(?:{media})\s+(?:van|over|met)\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:(?:iets|wat|het nieuwste|de nieuwste|de laatste)\s+van)\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:die|dat)\s+ene\s+(?:site|website|app|spel|game)\s+", "", text, flags=re.I)
    return text.strip()


def google_search(label):
    return "web_search", label, "https://www.google.com/search?" + urlencode({"q": label})


VIDEO = r"video|videootje|filmpje|clip|clipje|vid|vlog|aflevering|liedje|nummer|lied|song|track|muziekje"
VIDEOS = r"video'?s|filmpjes|clips|vlogs|afleveringen|liedjes|nummers|songs"
NEWEST = r"nieuwste|laatste|nieuwe|recentste|meest recente|newest|latest"


def youtube_play(query, newest=False):
    """Play one concrete video; the engine finds it (jesse/youtube.py) and falls back to a search."""
    return "youtube_play", query.strip(' "“”‘’.,!?'), "newest" if newest else "top"


def play_request(text):
    """'open een video van mrbeast op youtube', 'zet het nieuwste filmpje van X op', 'speel iets van Taylor Swift'."""
    text = re.sub(r"^(?:open|ga naar|start)\s+(?:youtube|yt)\s+(?:en\s+(?:dan\s+)?)?", "", text, flags=re.I)
    # "laat me een filmpje van X zien", "ik wil een video van X kijken": the verb comes last.
    text = re.sub(r"^(?:laat (?:me|mij)|ik wil(?: graag)?|ik zou graag|mag ik)\s+(.+?)\s+(?:zien|kijken|bekijken|horen|luisteren)([.!?]*)$",
                  r"toon \1\2", text, flags=re.I)
    verb = r"(?:open|speel|zet|start|kijk|bekijk|toon|draai|laat(?: (?:me|mij))? (?:zien|horen)|play|watch)"
    tail = r"(?:\s+(?:op|via|in|on)\s+(?:youtube|yt))?(?:\s+(?:af|op|aan|voor (?:me|mij)))?[.!?]?"
    one = re.fullmatch(rf"{verb}\s+(?:(?:een|de|het|ne|nen|'n|die|dat|eens|is)\s+)*(?:({NEWEST})\s+)?(?:(?:{VIDEO})\s+)"
                       rf"(van|met|over|door)\s+(.+?){tail}", text, re.I)
    if one:  # "de nieuwste video van X" is X's newest upload; "een nieuwe video over vulkanen" is just a video
        return youtube_play(one[3], newest=bool(one[1]) and one[2].casefold() == "van")
    named = re.fullmatch(rf"{verb}\s+(?:het|dat|een|de)\s+(?:nummer|liedje|lied|song|track|video|filmpje|clip)\s+"
                         rf"(?!van\b|met\b|over\b)(.+?){tail}", text, re.I)
    if named:
        return youtube_play(named[1])
    some = re.fullmatch(rf"{verb}\s+(?:iets|wat|een beetje|wat muziek|muziek|een liedje|een nummer)\s+(?:van|met)\s+(.+?){tail}",
                        text, re.I)
    if some:
        return youtube_play(some[1])
    on_youtube = re.fullmatch(r"(?:speel|zet|draai|play)\s+(?!(?:iets|wat|een|de|het)\b)(.+?)\s+(?:op|via|on)\s+(?:youtube|yt)"
                              r"(?:\s+(?:af|op|aan))?[.!?]?", text, re.I)
    if on_youtube and not re.search(rf"\b(?:{VIDEOS})\b", on_youtube[1], re.I):
        return youtube_play(on_youtube[1])
    return None


def youtube_search(label):
    label = core_target(label)
    return "youtube_search", label, "https://www.youtube.com/results?" + urlencode({"search_query": label})


def lookup(name):
    """An unknown destination: the engine finds the real site instead of showing search results.

    Only name-like text qualifies; a whole sentence ("wie is X? kan je iets openen") goes to the chat instead.
    """
    name = name.strip(' "“”‘’.,!?')
    if (command_parts(name) or not name or "?" in name or re.fullmatch(NOT_PLACES, name, re.I) or len(name.split()) > 6 or
            re.search(r"\b(?:wie|wat|waarom|hoe|wanneer|welke|kan|kun|wil|je|jij|ik|iets|who|what|why|how)\b", name, re.I)):
        return None
    return "lookup", name, None


THINGS = (r"deur|raam|ramen|tv|televisie|verwarming|licht|lichten|lamp|gordijn|gordijnen|koelkast|frigo|oven|"
          r"wasmachine|vaatwasser|droogkast|auto|garage|kast|lade|fles|doos|pakje|pakket|brief|mond|ogen|hart|boek|"
          r"vraag|cadeau|cadeautje|poort|hek|kraan|douche|bad|airco|ventilator|radio|muziekinstallatie|speaker|"
          r"wekker|timer|alarm|herinnering|kamer|winkel|zaak|deur van \w+|rits|tas|jas|map")


def unknown_or_lookup(name):
    """Unknown names: things in the house are never websites; "de/het ..." first asks what is meant."""
    clean = name.strip(' "“”‘’.,!?')
    bare = re.sub(r"^(?:de|het|een|mijn|m'n|je|jouw|onze|ons)\s+", "", clean, flags=re.I)
    last = bare.split()[-1] if bare.split() else ""
    if (re.fullmatch(THINGS, bare, re.I) or re.fullmatch(NOT_PLACES, bare, re.I)
            or (len(bare.split()) <= 3 and re.fullmatch(THINGS, last, re.I))):
        return None
    action = lookup(clean)
    if action and bare != clean:
        return "unknown_target", clean, None
    return action


def roblox_command(text):
    compound = re.fullmatch(
        r"(?:(?:graag|please) )?(?:ga naar|open|surf naar|go to)\s+roblox\s*,?\s+en\s+"
        r"(?:speel|start|open)\s+(.{1,120})", text, re.I,
    )
    standalone = re.fullmatch(r"(?:speel|start|open)\s+(.{1,120}?)\s+(?:op|in)\s+roblox[.!?]?", text, re.I)
    known_only = re.fullmatch(r"(?:speel|start|open)\s+(.{1,120})", text, re.I)
    match = compound or standalone or known_only
    if not match:
        return None
    title = " ".join(match[1].strip(" \t.!?\"'“”‘’").split())
    if game := ROBLOX_GAMES.get(title.casefold()):
        return "roblox_game", *game
    search_title = ROBLOX_SEARCH_TITLES.get(title.casefold())
    if title and (compound or standalone or search_title):
        title = search_title or title
        query = urlencode({"Keyword": title})
        return "roblox_search", title, f"https://www.roblox.com/discover/?{query}"
    return None


def installed_shortcut(name, alternative=None):
    if os.name != "nt":
        return None
    names = {name_key(name), name_key(alternative or name)}
    for variable in ("APPDATA", "PROGRAMDATA"):
        if base := os.getenv(variable):
            menu = Path(base) / "Microsoft/Windows/Start Menu/Programs"
            matches = [link for link in menu.rglob("*.lnk") if name_key(link.stem) in names]
            if len(matches) == 1:
                return "shortcut", matches[0].stem, str(matches[0])
    return None


POLITE = r"(?:aub|a\.u\.b\.?|alsjeblieft|alsjeblief|alstublieft|astublieft|asjeblieft|please|pls|plz|graag|dan|nu|maar|ff|effe)"
NOT_PLACES = (r"bed|school|huis|thuis|werk|buiten|binnen|de wc|wc|toilet|slapen|de winkel|winkel|de kerk|de dokter|de les|"
              r"les|de klas|klas|mama|papa|oma|opa|jesse|mij|me|jou|je|hem|haar|ons|daar|hier|boven|beneden|het eten|eten")


KNOWN_LABELS = {label.casefold(): label for label in SITES if not label.endswith(" op YouTube")}
KNOWN_LABELS.update({name.casefold(): name + " op YouTube" for name in CHANNELS})


def tidy(prompt):
    """Drop what changes nothing about the request: greetings to Jesse, politeness and filler words."""
    text = " ".join(prompt.strip().split())
    text = re.sub(r"^(?:(?:hey|hoi|yo|hallo|oké|ok|oke|euh|eh)\s*,?\s*)?jesse\s*[,:!]?\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:hey|hoi|yo|oké|ok|oke|euh|eh|allee|allez|ey|hé|he|zeg|kom|oei|nou|nu)\s*,?\s+(?=\S)", "", text, flags=re.I)
    text = re.sub(r"[\s,]+jesse[.!?]*$", "", text, flags=re.I)
    text = re.sub(rf"(?:[\s,]+{POLITE})+([.!?]*)$", r"\1", text, flags=re.I)
    text = re.sub(r"^(?:graag|please)\s+", "", text, flags=re.I)
    text = re.sub(r"^((?:kan|kun|wil|zou) (?:je|jij|u) )(?:(?:misschien|alsjeblieft|alstublieft|toch|graag)\s+)+",
                  r"\1", text, flags=re.I)
    spans = quoted_spans(text) or []
    text = re.sub(r"(?<![\w.])(?:ne keer|nen keer|efkes|effekes|even|eens|effe|ff|gauw|snel)(?![\w.])\s*",
                  lambda match: match[0] if any(left <= match.start() < right for left, right in spans) else '',
                  text, flags=re.I).strip()
    text = re.sub(r"^(?:opne|oepn|opn|ope|opeb|opem|openn)\b", "open", text, flags=re.I)
    return re.sub(r"\s+([.!?]+)$", r"\1", text)


def capability_question(text):
    """Generic abilities and personal habits do not ask for a desktop action."""
    text = text.strip().rstrip('?.!').strip().replace('’', "'")
    if re.match(r'^(?:speel|kijk|luister|gebruik|bezoek|open)\s+(?:je|jij)\s+'
                r'(?:ook|graag|vaak|soms|weleens|wel eens|altijd)\b', text, re.I):
        return True
    return bool(re.fullmatch(
        r'(?:kan|kun)\s+(?:je|jij)\s+(?:(?:ook|zelf|eigenlijk|überhaupt)\s+)*'
        r'(?:games|spellen|spelletjes|videospellen|apps|programma\x27s|programmas|bestanden|documenten|'
        r'pdf\x27s|pdfs|pdf|mappen|websites|video\x27s|videos|muziek)\s+'
        r'(?:openen|lezen|bewerken|maken|besturen|starten|spelen|bekijken|afspelen)', text, re.I))


def single_command(prompt):
    text = tidy(prompt)
    if capability_question(text) or re.match(r"^(?:hoe|waarom|wat als|leg uit|how to)\b", text, re.I):
        return None
    if media_action := spotify.request(text):
        return media_action
    reading = (re.fullmatch(r'lees\s+(?:(?:het|de|mijn)\s+)?(?:(?:bestand|document|pdf)\s+)?(.+?)[?!]?', text, re.I)
               or re.fullmatch(r'vat\s+(?:(?:het|de|mijn)\s+)?(?:(?:bestand|document|pdf)\s+)?(.+?)\s+samen[.!?]?', text, re.I))
    if reading and not re.search(r'\b(?:niet|geen)\b', text, re.I):
        value = re.sub('["“”]', '', reading[1]).strip()
        if re.fullmatch(r'(?:[A-Za-z]:[\\/])?[^:*?"<>|]+\.(?:pdf|docx|xlsx|pptx|txt|md|csv|json|html|log)'
                        r'(?:\s+(?:uit|in|op) (?:mijn |de |het )?(?:downloads|documenten|bureaublad))?', value, re.I):
            return 'read_file', 'Document lezen', value
    if re.fullmatch(r"(?:wat (?:kun|kan) j(?:e|ij) (?:allemaal|eigenlijk|zoal|precies)(?: doen)?|wat (?:kun|kan) j(?:e|ij) doen|"
                    r"wat zijn je (?:functies|mogelijkheden)|help|hulp|what can you do)[?!.]?", text, re.I):
        return "help", "Computer", None
    if re.fullmatch(r"(?:wat (?:kun|kan) j(?:e|ij) (?:op|met) (?:mijn|deze) (?:pc|computer)|"
                    r"(?:kan|kun) j(?:e|ij) (?:mijn|de) (?:pc|computer) (?:aanraken|besturen))[?!.]?", text, re.I):
        return "help", "Computer", None
    if re.fullmatch(r"(?:zet|schakel) (?:mijn |de |deze )?(?:pc|computer|laptop) (?:uit|af)|"
                    r"sluit (?:mijn |de |deze )?(?:pc|computer|laptop) af|"
                    r"(?:(?:kun|kan|wil) (?:jij|je) )?(?:mijn |de |deze )?(?:pc|computer|laptop) (?:afzetten|uitzetten|afsluiten)",
                    text.rstrip(".!?"), re.I):
        return "shutdown", "Computer afsluiten", None
    # Only something that is clearly a file goes to the Recycle Bin: "verwijder de laatste zin" is about the chat.
    delete = re.fullmatch(r"(?:verwijder|wis|gooi)\s+(?:(?:het |de |mijn )?(bestand|map)\s+)?(.+?)(?:\s+weg)?[.!]?", text, re.I)
    if delete and (delete[1] or re.search(r"\.[a-z0-9]{1,5}\b|[\\/]|\b(?:uit|in|van) (?:mijn |de )?"
                                          r"(?:downloads|documenten|bureaublad|desktop|map)\b", delete[2], re.I)):
        return "recycle", "Naar de Prullenbak", delete[2]
    if re.fullmatch(r"(?:welke vensters (?:staan|zijn) open|toon (?:de )?open vensters)[?!.]?", text, re.I):
        return "windows", "Open vensters", None
    click = re.fullmatch(r'klik op ["“](.+?)["”] in (.+)', text, re.I)
    if click:
        return "control", click[1], click[2]
    listing = re.fullmatch(r"(?:toon de inhoud van|wat staat er in) (?:de map )?(.+?)\??", text, re.I)
    if listing:
        return "list_files", "Map bekijken", listing[1]
    search_first = re.fullmatch(r"zoek (?:op|in) google (?:naar )?(.+)", text, re.I)
    if search_first:
        return google_search(search_first[1])
    search = re.fullmatch(r"zoek (.+?) (?:op|in|via) google(?: chrome)?[.?!]?", text, re.I)
    if search:
        return google_search(search[1])
    if not re.search(r"\b(?:niet|geen)\b", text, re.I):
        results = re.fullmatch(r"(?:toon|open|laat) (?:me |mij )?(?:de )?zoekresultaten (?:voor|van) "
                               r"(.+?) (?:op|via) (youtube|yt|google)(?: zien)?[.!?]?", text, re.I)
        if results:
            term, site = results.groups()
            return google_search(term) if site.casefold() == "google" else youtube_search(term)
        upload = re.fullmatch(r"(?:toon|open|speel|bekijk) (?:de |het )?(?:nieuwste|laatste|recentste) "
                              r"upload van (.+?) (?:op|via) (?:youtube|yt)(?: af)?[.!?]?", text, re.I)
        if upload:
            return youtube_play(upload[1], newest=True)
    if not re.search(r"\b(?:niet|geen)\b", text, re.I) and (play := play_request(text)):
        return play
    youtube = (re.fullmatch(r"(?:zoek|speel|zet|kijk|bekijk|play|watch|search)\s+(?:naar\s+)?(.+?)\s+(?:op|via|in|on)\s+"
                            r"(?:de\s+)?(?:youtube|yt)(?:\s+(?:op|af|aan))?[.!?]?", text, re.I)
               or re.fullmatch(r"(?:open|ga naar|start)\s+(?:youtube|yt)\s+(?:en\s+)?(?:zoek|speel|zet|kijk|bekijk)\s+"
                               r"(?:naar\s+)?(.+?)(?:\s+(?:op|af|aan))?[.!?]?", text, re.I)
               or re.fullmatch(r"(?:zoek|search)\s+(?:op|in)\s+(?:youtube|yt)\s+(?:naar\s+)?(.+?)[.!?]?", text, re.I))
    if youtube and not re.search(r"\b(?:niet|geen)\b", youtube[1], re.I):
        wanted = core_target(youtube[1])
        channel = named_site(wanted)
        if channel and channel[0] == "website" and "youtube.com/@" in channel[2]:
            return channel
        return youtube_search(wanted)
    web = (re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij) )?(?:even |eens )?(?:zoeken|googlen|zoek|google)\s+"
                        r"(?:op (?:internet|het internet|het web|google)\s+)?(?:naar|op)\s+(.+?)[.!?]?", text, re.I)
           or re.fullmatch(r"(?:google|googel)\s+(?:even |eens )?(?!naar\b)(.+?)[.!?]?", text, re.I)
           or re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij) )?(?:even |eens |voor (?:me|mij) )*(.+?)\s+"
                           r"(?:opzoeken|googlen|op internet zoeken)(?: voor (?:me|mij))?[.!?]?", text, re.I))
    if web and not re.search(r"\b(?:niet|geen)\b", web[1], re.I):
        return google_search(re.sub(r"^(?:even|eens|voor (?:me|mij))\s+", "", web[1].strip(' "“”'), flags=re.I))
    # "zoek pizza in de buurt" searches; "zoek een rijmwoord" or "zoek het zelf maar uit" is a chat request.
    plain_search = re.fullmatch(r"zoek\s+(?!(?:een|iets|het|dat|dit|mij|me|je|jezelf|maar|eens|uit|wat)\b)(.+?)[.!?]?",
                                text, re.I)
    if plain_search and not re.search(r"\b(?:naam|namen|rijm\w*|woord\w*|synoniem\w*|idee\w*|uit|niet|geen)\b",
                                      plain_search[1], re.I):
        return google_search(plain_search[1].strip(' "“”'))
    # Music and videos without naming YouTube: "speel een liedje van Drake", "zet een filmpje van katten op".
    media = re.fullmatch(r"(?:speel|zet|draai|start|toon|laat (?:me|mij) (?:horen|zien))\s+(?:een |de |het |wat |iets )?"
                         r"(?:(?:nieuwste|laatste|nieuwe|leuke|leukste|grappige|grappigste|beste|bekendste) )?"
                         r"(?:liedje|liedjes|nummer|nummers|song|songs|muziek|filmpje|filmpjes|video|video's|videos|"
                         r"clip|clips|muziekje)\s+(?:van|over|met)\s+(.+?)(?:\s+(?:op|af|aan|voor (?:me|mij)))?[.!?]?",
                         text, re.I)
    media = media or re.fullmatch(r"(?:speel|zet|draai|start)\s+(?:het|dat|een|de)\s+(?:nummer|liedje|lied|song|clip)\s+"
                                  r"(.+?)(?:\s+(?:op|af|aan))?[.!?]?", text, re.I)
    if media and not re.search(r"\b(?:niet|geen)\b", media[1], re.I):
        return youtube_search(media[1].strip(' "“”'))
    # A known name on its own: "youtube!", "mag ik netflix", "ik wil tiktok".
    bare = re.sub(r"^(?:mag ik|ik wil|geef me|geef mij|doe maar|nu)\s+", "", text.rstrip("!.? "), flags=re.I)
    if (label := KNOWN_LABELS.get(bare.casefold())) and len(bare) >= 4:
        return site_action(label)
    text = re.sub(r"^(?:nee[, ]+|graag\s+)", "", text, flags=re.I)
    # Everyday phrasing: "ik wil mrbeast kijken", "laat me netflix zien", "zet youtube even aan".
    wish = re.fullmatch(r"(?:ik wil(?: graag)?|ik zou graag|laat me|laat mij|mag ik)\s+(?:even\s+|eens\s+)?(.+?)\s+"
                        r"(?:zien|kijken|bekijken|openen|spelen|gebruiken|bezoeken)[.!?]?", text, re.I)
    switch_on = re.fullmatch(r"zet\s+(?:even\s+|eens\s+)?(.+?)\s+(?:aan|op)[.!?]?", text, re.I)
    door = (re.fullmatch(r"doe\s+(.+?)\s+open[.!?]?", text, re.I)
            or re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij)\s+)?(.+?)(?:\s+voor (?:me|mij))?\s+open\s?doen[.!?]?", text, re.I))
    towards = (re.fullmatch(r"(?:ik wil(?: graag)?|ik zou graag|ik wil nu|mag ik)\s+naar\s+(.+?)(?:\s+gaan)?[.!?]?", text, re.I)
               or re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij)\s+)?(?:me|mij)\s+naar\s+(.+?)\s+(?:brengen|sturen|leiden)[.!?]?",
                               text, re.I))
    show = re.fullmatch(r"(?:toon|laat zien)\s+(?:me\s+|mij\s+)?(.+?)[.!?]?", text, re.I)
    boot = re.fullmatch(r"(?:start|zet)\s+(.+?)\s+(?:op|aan)[.!?]?", text, re.I)
    for natural in (wish, switch_on, door, towards, show, boot):
        if natural and not re.match(r"(?:een|iets|weten|wat|hoe|de (?:pc|computer|laptop)|mijn (?:pc|computer|laptop)|"
                                    r"het (?:licht|geluid|volume))\b", natural[1], re.I):
            text = "open " + natural[1]
            break
    go = re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij) )?(?:even )?naar (.+?) gaan[.!?]?", text, re.I)
    if go:
        text = "ga naar " + go[1]
    browser_suffix = re.compile(rf"\s+(?:op|via|in|met) (?:(?:de|mijn) )?(?:google|{BROWSER})[.?!]?$", re.I)
    browser = browser_suffix.search(text)
    if browser:
        text = text[:browser.start()].strip()
    if re.search(r"\b(?:niet|geen)\b", text, re.I):
        return None
    reversed_open = re.fullmatch(r"(?:(?:kan|kun|wil|zou) (?:je|jij)\s+)?(.+?)(?: voor (?:me|mij))?"
                                 r"(?:\s+(?:kunnen|willen|gaan))?\s+(?:openen|aanzetten|opzetten|starten|opstarten)[?!.]?",
                                 text, re.I)
    if reversed_open:
        text = "open " + reversed_open[1]
        if inner := browser_suffix.search(text):
            browser = inner
            text = text[:inner.start()]
    if re.fullmatch(r"(?:(?:heb|krijg) je toegang tot (?:mijn |deze )?(?:lokale )?computer"
                    r"|(?:kan|kun) je (?:mijn |deze )?(?:lokale )?(?:computer|pc) bedienen)[.!?]?", text, re.I):
        return "help", "Computer", None
    if re.fullmatch(
        r"(?:maak(?: mij)? (?:een )?(?:screenshot|schermafbeelding|schermopname)"
        r"|take (?:a )?screenshot)(?: van (?:mijn|het) scherm)?[.!?]?",
        text, re.I,
    ):
        return "capture", "Hoofdscherm", None
    if re.fullmatch(r"(?:(?:neem|pak|schiet|maak)\s+)?(?:een |eens een )?(?:screenshot|schermafbeelding|printscreen|schermopname)"
                    r"(?: maken| nemen)?(?: van (?:mijn|het) scherm)?[.!?]?", text, re.I):
        return "capture", "Hoofdscherm", None
    browser_first = re.fullmatch(rf"(?:open|start) (?:de |mijn )?{BROWSER} en (?:ga naar|open|bezoek) (.+)", text, re.I)
    if browser_first:
        browser = True
        text = "open " + browser_first[1]
    if game := roblox_command(text):
        if game[0] == "roblox_game" and (browser or not re.search(r"\b(?:speel|start)\b", text, re.I)):
            return "website", game[1], f"https://www.roblox.com/games/{game[2]}"
        return game
    target_text = re.fullmatch(r"(?:(?:graag|please) )?(?:open|start|ga naar|surf naar|go to|breng (?:me|mij) naar)\s+(.+)", text, re.I)
    if not target_text:
        target_text = re.fullmatch(r"(?:(?:kun|kan|wil) je|zou je)\s+(.+?)\s+openen[.!?]?", text, re.I)
    if not target_text:
        return None
    target = target_text[1].strip()
    if re.search(r"\b(?:site|website|app|programma|map|folder|spel|game|kanaal)\b.*\b(?:waar|waarop|waarmee|genaamd|heet)\b", target, re.I):
        extracted = core_target(target)
        if extracted == target:
            return "choose_site", target, ()
        target = extracted
    if disk := re.fullmatch(r"([A-Za-z]):[\\/]?", target):
        letter = disk[1].upper()
        return "folder", "Schijf " + letter, letter + ":\\"
    if re.match(r'^["“]?[A-Za-z]:[\\/]', target):
        return "open_path", "Bestand of map", target
    # A local document name is not a website or a Google query.
    file_target = re.sub(r'^(?:(?:het|de|mijn)\s+)?(?:bestand|document|pdf(?:-bestand)?)\s+', '', target, flags=re.I)
    file_target = re.sub('["“”]', '', file_target).strip().rstrip('?!')
    file_match = re.fullmatch(r'([^/\\:*?"<>|]+\.(?:pdf|docx|xlsx|pptx|txt|md|csv|json|log))'
                             r'(?:\s+(?:uit|in|op) (?:mijn |het |de )?(downloads|documenten|bureaublad))?',
                             file_target, re.I)
    if file_match:
        if file_match[2]:
            return 'open_path', 'Bestand', file_target
        return 'ask', f'Waar staat {file_match[1]}? Geef bijvoorbeeld “{file_match[1]} uit Downloads” of het volledige pad.', None
    target = re.sub(r"\s+(?:(?:voor (?:me|mij)\s+)?(?:op(?:zoeken|zoekt)|zoeken|vinden)(?:\s+en)?)$", "", target, flags=re.I)
    page = re.fullmatch(r"(?:(?:de|het|een|hun|zijn|haar|mijn)\s+)?(?:officiële\s+|officiele\s+)?"
                        r"(?:site|website|webpagina|pagina|webshop|app|homepage)\s+van\s+(.+)", target, re.I)
    if page:
        target = page[1].strip()
        if known := named_site(target):  # "de app van spotify" is simply Spotify
            return known
    # "mijn downloads map", "de map downloads"
    folder_suffix = re.fullmatch(r"(?:(?:mijn|m'n|de|het)\s+)?(.+?)\s*-?(?:map|folder)", target, re.I)
    if folder_suffix and folder_suffix[1].casefold() in FOLDERS and not browser:
        return "folder", *FOLDERS[folder_suffix[1].casefold()]
    target_name = re.sub(r"(?:\s+(?:even|eens|alsjeblieft|alstublieft|aub|voor me|voor mij))+(?:[.?!])?$", "", target, flags=re.I)
    supplied_name = re.sub(r"^(?:(?:even|eens|aub)\s+)+", "", target_name, flags=re.I).strip()
    target_name = re.sub(r"^(?:(?:even|eens|mijn|m’n|m'n|de|het|aub)\s+)+", "", target_name, flags=re.I)
    local_app = bool(re.search(r"^(?:app|programma)\s|\sapp[.?!]?$", target_name, re.I))
    web_only = bool(browser or page or re.match(r"^(?:website|site|webversie van)\s", target_name, re.I))
    target_name = re.sub(r"^(?:app |programma |website |site |webversie van |map )|\sapp[.?!]?$", "", target_name, flags=re.I)
    target = target_name.strip(' "“”')
    if page:
        target = target_name = supplied_name = page[1].strip()
    on_youtube = re.fullmatch(r"(.+?)\s+(?:op|in|on)\s+(?:youtube|yt)", target, re.I)
    if on_youtube and not web_only:
        who = core_target(on_youtube[1])
        found = named_site(who)
        if found and found[0] == "website" and "youtube.com/@" in found[2]:
            return found
        return youtube_search(who)
    # Music and videos: "muziek van coldplay", "filmpjes van honden", "het nummer blinding lights".
    media = (re.fullmatch(r"(?:(?:de|het|een|wat|die|dat|ne|nen)\s+)?(?:(?:nieuwste|laatste|nieuwe|recent|recente|leuk|leuke|grappig|grappige|tof|toffe|goeie)\s+)*(?:muziek|liedjes?|nummers?|songs?|filmpjes?|"
                          r"video'?s?|clips?)\s+(?:van|over|met)\s+(.+)", target, re.I)
             or re.fullmatch(r"(?:het|dat|een)\s+(?:nummer|liedje|lied|song)\s+(.+)", target, re.I))
    if media and not browser:
        return youtube_search(media[1].strip())
    # "het kanaal van MrBeast", "mrbeast zijn kanaal", "MrBeast op YouTube" open the channel.
    channel = re.fullmatch(r"(?:het |de |zijn |haar )?(?:(?:youtube|yt)(?:[- ]?kanaal)?|kanaal) van (.+)|"
                           r"(.+?)(?:'s|’s|\s+zijn|\s+haar|\s+z'n|\s+z’n|\s+zn|\s+d'r|\s+der)\s+(?:youtube[- ]?)?kanaal|"
                           r"(.+?)\s+(?:op|on)\s+youtube", target, re.I)
    if channel and not web_only:
        who = core_target(next(group for group in channel.groups() if group))
        found = named_site(who)
        if found and found[0] == "website" and "youtube.com/@" in found[2]:
            return found
        if not re.fullmatch(r"youtube|yt", who, re.I):
            return youtube_search(who)
    target = core_target(target)
    name = target.casefold().rstrip(".!?")
    if not web_only and re.match(r"^(?:(?:even|eens|mijn|de) )*map ", supplied_name, re.I):
        if name in FOLDERS:
            return "folder", *FOLDERS[name]
        return "open_path", "Map", target
    if re.fullmatch(BROWSER, name):
        return named_site("google")
    if name in PROGRAMS and not web_only:
        return "program", *PROGRAMS[name]
    if name in FOLDERS and not web_only:
        return "folder", *FOLDERS[name]
    if name in ALIASES:
        key = ALIASES[name]
        integration = APPS[key]
        via_web = web_only or (integration.desktop and integration.web and not local_app)
        return ("app_web" if via_web else "app"), integration.name, key
    if local_app and not web_only:
        match = installed_shortcut(name, SITE_NAMES.get(name_key(name)))
        if match:
            return match
        if site := named_site(name):
            if site[0] == "website":
                return "choose_site", target, (site[1],)
        return "missing_app", name, None
    if site := named_site(name):
        return site
    if not web_only:
        disk = re.fullmatch(r"(?:schijf ([a-z]):?|([a-z])[- ]schijf)", name)
        if disk:
            letter = (disk[1] or disk[2]).upper()
            return "folder", "Schijf " + letter, letter + ":\\"
    if re.fullmatch(r"https?://[^\s<>\x00-\x1f\x7f\"\\]{1,2048}", target, re.I):
        try:
            url = urlsplit(target)
            if url.hostname and not url.username and url.password is None:
                return "website", url.hostname, target
        except ValueError:
            pass
    if re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[a-zA-Z]{2,24}(?:/[^\s<>\\\x00-\x1f]*)?", target):
        return "website", target, "https://" + target
    if re.fullmatch(r"[\w .&()+-]{1,100}", name):
        if not web_only and text.casefold().startswith("start ") and (shortcut := installed_shortcut(name, supplied_name)):
            return shortcut
        if suggestion := named_site(name, suggest=True):
            return suggestion
    if web_only and name and not re.search(r"[:/\\]", target):
        return lookup(target) if page else unknown_or_lookup(target)
    if text.casefold().startswith("start ") and not local_app and not web_only:
        return None
    if not re.search(r"[:/\\]", target):
        return unknown_or_lookup(core_target(supplied_name))
    return None


# Split only at an explicit next instruction outside quoted text. Search terms,
# titles and message bodies may themselves contain "en open ...".
NEXT_COMMAND = (r"open|start|ga naar|zoek|google|maak|schrijf|stel|vertel|leg uit|vat|"
                r"speel|toon|sluit|verwijder|zet|klik|typ|type|druk|scroll|wissel|selecteer|focus|sla|stuur|verstuur|verzend|lees")
COMMAND_BOUNDARY = re.compile(
    rf'(?:\s+(?:en(?:\s+dan)?|en\s+daarna|daarna|vervolgens)\s+|[;\n]+\s*)(?=(?:{NEXT_COMMAND})\b)', re.I)


def quoted_spans(prompt):
    # Record quoted spans before considering any separators. An unfinished quote
    # makes the whole request ambiguous, including instructions before that quote.
    closing, opened = None, 0
    quoted = []
    pairs = {'"': '"', '“': '”', '‘': '’', "'": "'"}
    for index, character in enumerate(prompt):
        inside_word = (index > 0 and index + 1 < len(prompt)
                       and prompt[index - 1].isalnum() and prompt[index + 1].isalnum())
        if character == "'" and inside_word:
            continue
        if closing:
            if character == closing:
                quoted.append((opened, index + 1))
                closing = None
        elif character in pairs:
            closing, opened = pairs[character], index
    return None if closing else quoted


def unquoted_text(prompt):
    spans = quoted_spans(prompt)
    if spans is None:
        return None
    result, start = [], 0
    for left, right in spans:
        result.append(prompt[start:left])
        start = right
    return " ".join([*result, prompt[start:]])


def command_parts(prompt):
    quoted = quoted_spans(prompt)
    if quoted is None:
        return None
    start, parts = 0, []
    for match in COMMAND_BOUNDARY.finditer(prompt):
        if any(left <= match.start() < right for left, right in quoted):
            continue
        parts.append(prompt[start:match.start()].strip(" ,"))
        start = match.end()
    return [*parts, prompt[start:].strip()] if parts else []


def mail_command(prompt, service):
    if not re.fullmatch(r"(?:https://)?mail\.google\.com(?:/.*)?", service, re.I):
        return None
    if re.match(r"^open\b", prompt, re.I) and not re.search(r"\bnieuw(?:e)?\b", prompt, re.I):
        return None
    if not re.match(r"^(?:maak|schrijf|stel|open)\s+(?:(?:nu|dan|even)\s+)?(?:een |nieuw |nieuwe |een nieuwe? )?"
                    r"(?:e[- ]?mail|mail|bericht|concept)\b", prompt, re.I):
        return None
    if re.fullmatch(r"(?:maak|schrijf|stel|open)\s+(?:een )?(?:e[- ]?mail|mail|bericht|concept)\s+(?:op\s+)?niet[.!?]?", prompt, re.I):
        return None
    fields = {"view": "cm", "fs": "1"}
    header = re.split(r"\bmet (?:de )?(?:tekst|inhoud)\b", prompt, maxsplit=1, flags=re.I)[0]
    recipient_header = re.split(r"\b(?:met )?onderwerp\b", header, maxsplit=1, flags=re.I)[0]
    recipient = re.search(r"\baan\s+([\w.+-]+@[\w.-]+\.[a-z]{2,})\b", recipient_header, re.I)
    if recipient:
        fields["to"] = recipient[1]
    subject = re.search(r'(?:met )?onderwerp\s*[:=]?\s*["“]([^"”]+)["”]', header, re.I)
    if subject:
        fields["su"] = subject[1]
    # Only explicitly quoted text is copied verbatim into the draft.
    body = re.search(r'(?:met (?:de )?tekst|met (?:de )?inhoud)\s*[:=]?\s*["“‘\'](.*)["”’\']\s*[.!?]?$', prompt, re.I | re.S)
    if body:
        fields["body"] = body[1]
    return "compose", prompt, "https://mail.google.com/mail/u/0/?" + urlencode(fields)


def parse_command(prompt):
    if re.fullmatch(r"(?:maak|schrijf)\s+(?:een |nieuw |een nieuw )?gmail[.!?]?", tidy(prompt), re.I):
        return mail_command("maak een e-mail", "https://mail.google.com/")
    parts = command_parts(prompt)
    if parts is None:
        return "unknown_target", "de opdracht met onafgemaakte aanhalingstekens", None
    if not parts:
        return single_command(prompt)
    first = single_command(parts[0])
    # A question, quotation or story must never become a desktop plan.
    if not first or first[0] in ("help", "unknown_target", "choose_site", "missing_app"):
        return None
    # Preserve the existing combined commands for YouTube, Roblox and Chrome.
    combined = single_command(prompt)
    if len(parts) == 2 and combined and combined[0] in ("youtube_search", "youtube_play", "roblox_game", "roblox_search"):
        return combined
    if len(parts) == 2 and re.fullmatch(rf"(?:open|start)\s+(?:de |mijn )?{BROWSER}", tidy(parts[0]), re.I):
        return single_command(parts[1])
    actions = [first]
    destination = browser_destination(first)
    for part in parts[1:]:
        email = mail_command(part, destination[1]) if destination else None
        if not email and re.search(r"\b(?:niet|geen)\b", part, re.I):
            # Keep negated instructions in the plan as a skipped step.
            actions.append(("skip", part, None))
            continue
        if email:
            if actions[-1] == first and len(actions) == 1:
                actions.clear()  # The compose address opens Gmail and the new message together.
            actions.append(email)
            destination = (email[1], email[2])
            continue
        if destination and "youtube.com" in (urlsplit(destination[1]).hostname or "") and re.match(r"^zoek\s", part, re.I):
            action = single_command("open youtube en " + part)
        else:
            action = single_command(part)
        if action:
            actions.append(action)
            if found := browser_destination(action):
                destination = found
        elif re.match(r"^(?:maak|genereer|ontwerp|schrijf|vertel|leg uit|vat|spreek)\b", part, re.I):
            actions.append(("request", part, None))
        else:
            actions.append(("clarify_task", part, None))
    return "sequence", "Opdrachten uitvoeren", actions


def launch_installed(value):
    from .installed import Entry, launch
    if value.startswith("shell:AppsFolder\\"):
        launch(Entry("", "app", "start", value.split("\\", 1)[1]))
    elif re.match(r"^(?:com\.epicgames\.launcher|steam)://", value):
        launch(Entry("", "game", "uri", value))
    else:
        raise ValueError("Onbekende manier om deze app te starten.")


def perform(action, target, *, check=lambda: None):
    kind, label, value = action
    if kind == "spotify":
        try:
            return spotify.control(value, automate, check), None
        except (ValueError, OSError) as exc:
            raise RuntimeError(str(exc)) from exc
    if kind == "compose":
        check()
        open_chrome(value)
        fields = parse_qs(urlsplit(value).query)
        missing = [question for key, question in (("to", "de ontvanger"), ("su", "het onderwerp"), ("body", "de berichttekst"))
                   if not fields.get(key)]
        detail = " Wat wil je invullen voor " + ", ".join(missing) + "?" if missing else " Je kunt het concept nu controleren."
        return "Ik heb in Gmail een nieuw bericht klaargezet." + detail, None
    if kind == "ask":
        return label, None
    if kind == "help":
        return ("Best veel! 😄\n\n"
                "- **Openen:** websites, apps, games, YouTube-kanalen en mappen. Probeer ‘open MrBeast’ of ‘zet Netflix aan’.\n"
                "- **Zoeken:** op YouTube of Google, bijvoorbeeld ‘zoek katten op YouTube’.\n"
                "- **Vragen beantwoorden:** ik zoek feiten op Wikipedia op en reken sommen exact uit.\n"
                "- **Mails:** een mail schrijven voor iemand, opzoeken wat erin moet, Gmail of Outlook openen en alles invullen. "
                "Versturen doe ik pas na jouw OK. Probeer ‘maak een mail voor Jan over de openingsuren van de bib’.\n"
                "- **Maken:** afbeeldingen, documenten (PDF, Word, Excel, PowerPoint), voice-overs, korte video's en muziek.\n"
                "- **Je pc:** screenshots, foto's bekijken, vensters bedienen, bestanden naar de Prullenbak en je pc afsluiten.\n\n"
                "Zeg maar wat je wilt!", None)
    if kind in ("open_path", "list_files"):
        try:
            path = personal_path(value)
            if kind == "list_files":
                if not path.is_dir():
                    return f"{path.name} is een bestand. Welke map wil je bekijken?", None
                from itertools import islice
                entries = list(islice(path.iterdir(), 36))
                names = [entry.name for entry in entries[:35]]
                if len(entries) > 35:
                    names.append("… (meer bestanden in deze map)")
                return (str(path) + "\n" + "\n".join(names) if entries else f"{path} is leeg."), None
            if not path.is_dir() and path.suffix.lower() not in (
                ".txt", ".md", ".csv", ".json", ".log", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".mp4", ".docx", ".xlsx", ".pptx"
            ):
                return "Deze bestandsextensie kan ik vanuit Chat niet openen.", None
            check()
            if path.suffix.lower() == '.pdf' and path.is_file():
                from .chrome import open_pdf
                open_pdf(path)
                return f'Ik heb Google Chrome gevraagd {path.name} te openen.', None
            os.startfile(str(path))
            return f"Ik heb Windows gevraagd {path.name} te openen.", None
        except (ValueError, OSError) as exc:
            raise RuntimeError(str(exc)) from exc
    if kind in ("shutdown", "recycle"):
        try:
            return system_action(kind, value, check), None
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(str(exc)) from exc
    if kind in ("windows", "control"):
        try:
            rows = automate({"action": "windows"})["windows"]
            if kind == "windows":
                return ("Open vensters:\n" + "\n".join(row["title"] for row in rows)
                        if rows else "Ik vind geen open gebruikersvensters."), None
            windows = [r for r in rows if r["title"].casefold() == value.casefold()]
            if len(windows) != 1:
                return "Welk venster bedoel je? Vraag ‘toon open vensters’ voor de exacte titel.", None
            hwnd = windows[0]["id"]
            controls = automate({"action": "inspect", "window": hwnd})["controls"]
            matches = [r for r in controls if r["click"] and r["label"].casefold() == label.casefold()]
            if len(matches) != 1:
                return f"Ik vind geen unieke zichtbare knop ‘{label}’ in {value}.", None
            check()
            result = automate({"action": "click", "window": hwnd, "element": matches[0]["id"],
                               "label": matches[0]["label"], "cursor": True})
            if result.get("done"):
                return f"Ik heb op ‘{label}’ geklikt in {value}.", None
            raise ValueError("Windows heeft de klik niet bevestigd.")
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    if kind == "capture":
        capture_primary_screen(target)
        return say("screenshot"), target.name
    if kind == "unknown_target":
        return (f"Bedoel je dat ik ‘{label}’ moet opzoeken en openen? Zeg ‘ja’, ‘zoek maar’ voor Google-resultaten, "
                f"of stuur het webadres.", None)
    if kind == "missing_app":
        return f"Ik vind ‘{label}’ niet in het Startmenu. Stuur ‘open’ gevolgd door de naam die je daar ziet.", None
    if kind == "choose_site":
        if len(value) == 1:
            return f"Wil je dat ik {value[0]} in Chrome open?", None
        return "Welke wil je openen? " + " · ".join(f"{i}. {name}" for i, name in enumerate(value, 1)), None
    if kind == "dismiss":
        return say("dismiss"), None
    try:
        if kind == "shortcut":
            os.startfile(value)
            return say("app", label=label), None
        if kind in ("launch", "launcher"):
            launch_installed(value)
            if kind == "launcher":
                return (f"{label} staat nog niet op je pc. Ik heb de launcher geopend, zodat je {label} daar kunt "
                        f"installeren en starten. 🎮"), None
            if value.startswith("com.epicgames.launcher:"):
                return f"Ik heb de Epic Games Launcher gevraagd {label} te starten. 🎮 Even geduld, het spel laadt.", None
            if value.startswith("steam:"):
                return f"Steam start {label} voor je. 🎮", None
            return say("app", label=label), None
        if kind == "roblox_game":
            try:
                os.startfile(f"roblox://placeId={value}")
            except OSError:
                open_chrome(f"https://www.roblox.com/games/{value}")
                return f"Ik heb de Roblox-pagina van {label} geopend. Klik daar op Spelen.", None
            return f"Ik heb Roblox gevraagd om {label} te starten.", None
        if kind == "roblox_search":
            open_chrome(value)
            return f"Ik heb op Roblox gezocht naar ‘{label}’ en de resultaten in Chrome geopend.", None
        if kind in ("web_search", "youtube_search", "lucky", "website"):
            open_chrome(value)
            playing = kind == "website" and value.startswith("https://www.youtube.com/watch?v=")
            return say("video" if playing else kind, label=label), None
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        if kind == "program":
            app = root / ("explorer.exe" if value == "explorer.exe" else "System32/" + value)
            command = [str(app)]
        else:
            command = [str(root / "explorer.exe"), value]
        try:
            subprocess.Popen(command, creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except PermissionError:
            os.startfile(command[0] if kind == "program" else value)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    except OSError as exc:
        raise RuntimeError(f"Windows kon {label} niet openen.") from exc
    return say("program" if kind == "program" else "folder", label=label), None


class BitmapInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
        ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
        ("image_size", wintypes.DWORD), ("x_pixels", wintypes.LONG), ("y_pixels", wintypes.LONG),
        ("colors", wintypes.DWORD), ("important", wintypes.DWORD),
    ]


def capture_primary_screen(target):
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    pointer = ctypes.c_void_p
    integer = ctypes.c_int
    user.GetDC.argtypes, user.GetDC.restype = [pointer], pointer
    user.ReleaseDC.argtypes = [pointer, pointer]
    gdi.CreateCompatibleDC.argtypes, gdi.CreateCompatibleDC.restype = [pointer], pointer
    gdi.CreateDIBSection.argtypes = [pointer, ctypes.POINTER(BitmapInfo), integer,
                                     ctypes.POINTER(pointer), pointer, wintypes.DWORD]
    gdi.CreateDIBSection.restype = pointer
    gdi.SelectObject.argtypes, gdi.SelectObject.restype = [pointer, pointer], pointer
    gdi.DeleteObject.argtypes = [pointer]
    gdi.DeleteDC.argtypes = [pointer]
    gdi.SetStretchBltMode.argtypes = [pointer, integer]
    gdi.StretchBlt.argtypes = [pointer, *([integer] * 4), pointer, *([integer] * 4), wintypes.DWORD]

    width, height = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    if width <= 0 or height <= 0:
        raise RuntimeError("Windows heeft geen actief hoofdscherm.")
    scale = min(1, 1920 / max(width, height))
    w, h = max(1, int(width * scale)), max(1, int(height * scale))
    screen = user.GetDC(None)
    if not screen:
        raise RuntimeError("Windows geeft Jesse geen toegang tot dit scherm.")
    memory = bitmap = old = None
    try:
        memory = gdi.CreateCompatibleDC(screen)
        pixels = pointer()
        info = BitmapInfo(ctypes.sizeof(BitmapInfo), w, -h, 1, 32)
        bitmap = gdi.CreateDIBSection(screen, ctypes.byref(info), 0, ctypes.byref(pixels), None, 0)
        if not memory or not bitmap or not pixels:
            raise RuntimeError("Windows kon geen schermopname voorbereiden.")
        old = gdi.SelectObject(memory, bitmap)
        gdi.SetStretchBltMode(memory, 4)
        if not old or not gdi.StretchBlt(memory, 0, 0, w, h, screen, 0, 0, width, height, 0x40CC0020):
            raise RuntimeError("Windows kon het scherm niet vastleggen.")
        bgra = ctypes.string_at(pixels, w * h * 4)
    finally:
        if old:
            gdi.SelectObject(memory, old)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if memory:
            gdi.DeleteDC(memory)
        user.ReleaseDC(None, screen)
    target.write_bytes(encode_png(w, h, bgra))


def encode_png(width, height, bgra):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    stride = width * 3 + 1
    scan = bytearray(stride * height)
    for y in range(height):
        row = bgra[y * width * 4:(y + 1) * width * 4]
        start = y * stride + 1
        stop = (y + 1) * stride
        scan[start:stop:3] = row[2::4]
        scan[start + 1:stop:3] = row[1::4]
        scan[start + 2:stop:3] = row[0::4]
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(scan, 3)) + chunk(b"IEND", b"")


def automate(action):
    import json
    from .providers import NO_CONSOLE

    action_type = action.get("action")
    if action_type not in ("windows", "inspect", "click", "write", "type", "scroll", "keys", "focus", "read", "spotify"):
        raise ValueError("Onbekende Windows-actie.")
    if action_type == "spotify" and action.get("transport") not in spotify.LABELS:
        raise ValueError("Onbekende Spotify-bediening.")
    if action_type not in ("windows", "spotify") and (type(action.get("window")) is not int or action["window"] <= 0):
        raise ValueError("Selecteer eerst een Windows-venster.")
    if any(type(action.get(option, False)) is not bool for option in ("cursor", "highlight", "allow_sensitive")):
        raise ValueError("Ongeldige instelling voor de aanwijzer of het veld.")
    if "expected_title" in action and (not isinstance(action["expected_title"], str) or len(action["expected_title"]) > 1000):
        raise ValueError("Ongeldige verwachte venstertitel.")
    if "focused_element" in action and not re.fullmatch(r"-?\d+(,-?\d+){0,18}", str(action["focused_element"])):
        raise ValueError("Ongeldige identiteit voor het actieve veld.")
    if action_type in ("click", "write"):
        if not re.fullmatch(r"-?\d+(,-?\d+){0,18}", str(action.get("element", ""))):
            raise ValueError("Inspecteer het venster voordat je een element bedient.")
        if not isinstance(action.get("label"), str) or len(action["label"]) > 500:
            raise ValueError("Ongeldig bedieningselement.")
    if action_type in ("write", "type") and (not isinstance(action.get("text"), str) or len(action["text"]) > 4000):
        raise ValueError("Gebruik maximaal 4.000 tekens.")
    if action_type == "scroll" and (type(action.get("amount")) is not int or not -20 <= action["amount"] <= 20 or not action["amount"]):
        raise ValueError("Scroll met 1 tot 20 stappen omhoog of omlaag.")
    if action_type == "keys":
        keys = action.get("keys")
        allowed = {"CTRL", "ALT", "SHIFT", "WIN", "ENTER", "TAB", "ESC", "SPACE", "BACKSPACE", "DELETE",
                   "UP", "DOWN", "LEFT", "RIGHT", "HOME", "END", "PAGEUP", "PAGEDOWN"}
        allowed.update("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        allowed.update(f"F{number}" for number in range(1, 13))
        if (not isinstance(keys, list) or not 1 <= len(keys) <= 5
                or any(not isinstance(key, str) or key not in allowed for key in keys)):
            raise ValueError("Onbekende toets of sneltoets.")
        if len(keys) > 1 and (len(set(keys)) != len(keys) or
                             any(key not in {"CTRL", "ALT", "SHIFT", "WIN"} for key in keys[:-1]) or
                             keys[-1] in {"CTRL", "ALT", "SHIFT", "WIN"}):
            raise ValueError("Zet de wijzigingstoetsen vooraan en de hoofdtoets achteraan.")
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = "& ([ScriptBlock]::Create([IO.File]::ReadAllText((Join-Path $env:JESSE_UIA_DIR 'uia.ps1'))))"
    if not AUTOMATION_LOCK.acquire(blocking=False):
        raise ValueError("Jesse is nog bezig met een Windows-actie.")
    try:
        response = subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                                  env={**os.environ, "JESSE_UIA_DIR": str(Path(__file__).resolve().parent),
                                       "JESSE_UIA_REQUEST": json.dumps(action, ensure_ascii=True)},
                                  timeout=18, check=True, capture_output=True, creationflags=NO_CONSOLE)
        result = json.loads(response.stdout.decode("utf-8-sig"))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Windows UI Automation reageert niet op deze actie.") from exc
    finally:
        AUTOMATION_LOCK.release()
    if result.get("error"):
        raise ValueError(result["error"][:220])
    return result
