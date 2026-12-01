"""Varied, upbeat wording for Jesse's fixed replies.

Every variant of a key keeps the same placeholders, so callers stay simple.
The previous choice per key is skipped, so the same line never repeats back to back.
"""
import random
import threading

LINES = {
    "website": (
        "Hup, {label} staat open in Chrome! 🚀",
        "Daar is {label}! Veel plezier.",
        "{label} is geopend in Google Chrome. Klaar voor actie!",
        "Komt eraan: {label} staat voor je klaar in Chrome.",
        "Gedaan! {label} is open.",
        "Zo, {label} staat open. Wat gaan we daar doen? 😄",
    ),
    "video": (
        "▶️ ‘{label}’ speelt af in Chrome. Veel kijkplezier!",
        "Daar gaat ie: ‘{label}’ staat op! 🍿",
        "Ik heb ‘{label}’ voor je opgezet.",
        "Komt eraan: ‘{label}’ speelt nu af. ▶️",
    ),
    "lucky": (
        "Ik heb {label} voor je opgezocht en meteen de beste treffer geopend. 🎯",
        "{label}? Gevonden! Ik heb het beste resultaat in Chrome geopend.",
        "Op jacht naar {label}… en raak! De beste treffer staat open.",
    ),
    "web_search": (
        "Ik heb op Google gezocht naar ‘{label}’. De resultaten staan open! 🔎",
        "Zoekresultaten voor ‘{label}’ staan klaar in Chrome.",
        "Google is al aan het graven naar ‘{label}’. Kijk maar!",
    ),
    "youtube_search": (
        "YouTube staat open met ‘{label}’. Popcorn erbij? 🍿",
        "Ik heb ‘{label}’ op YouTube opgezocht. Veel kijkplezier!",
        "Daar gaan we: YouTube-resultaten voor ‘{label}’.",
    ),
    "program": (
        "{label} is geopend!",
        "Hup, {label} staat open.",
        "Daar is {label}. Klaar om te beginnen!",
    ),
    "folder": (
        "{label} staat open in Verkenner. 📁",
        "Hier is {label}!",
        "Ik heb {label} voor je geopend.",
    ),
    "app": (
        "{label} is gestart! 🚀",
        "Ik heb {label} voor je geopend.",
        "Daar is {label}, veel plezier!",
    ),
    "screenshot": (
        "Klik! 📸 Je screenshot is gemaakt.",
        "Screenshot gemaakt. Hij staat hieronder.",
        "Vastgelegd! Hier is je scherm.",
    ),
    "dismiss": (
        "Oké, ik heb niets geopend. Zeg het maar als je iets anders wilt!",
        "Geen probleem, ik heb niets geopend.",
        "Helemaal goed, ik heb niets geopend.",
    ),
    "greeting": (
        "Hoi! Waar kan ik je mee helpen? 😄",
        "Hey hey! Wat gaan we doen?",
        "Yo! Zeg het maar, ik sta paraat.",
        "Hallo! Zin om iets te openen, te maken of gewoon te kletsen?",
        "Hoi! Wat staat er op het programma vandaag?",
    ),
    "time": (
        "Het is {time}. ⏰",
        "De klok zegt {time}.",
        "Het is nu precies {time}.",
    ),
    "date": (
        "Vandaag is het {date}. 📅",
        "Het is {date}.",
        "We zitten op {date}.",
    ),
    "documents": (
        "Je document is klaar! 📄 Je kunt het hieronder openen of downloaden.",
        "Klaar! Het document staat hieronder om te openen of te downloaden.",
    ),
    "images": (
        "Je afbeelding is klaar! 🎨",
        "Tadaa, hier is je afbeelding!",
        "De afbeelding is gegenereerd. Wat vind je ervan?",
    ),
    "audio": ("De voice-over is klaar! 🎙️", "Ingesproken en klaar: je voice-over staat hieronder."),
    "video": ("Je video staat klaar als MP4! 🎬", "Actie! De korte video is opgeslagen als MP4."),
    "music": ("Je muziekje is klaar! 🎵", "De instrumentale compositie is gemaakt. Zet je koptelefoon maar op!"),
    "transcript": ("De transcriptie is opgeslagen.",),
    "workflow": ("Klaar! De resultaten van de workflow staan in het ZIP-bestand.",),
}

_last = {}
_lock = threading.Lock()


def say(key, **values):
    options = LINES[key]
    with _lock:
        choices = [line for line in options if line != _last.get(key)] or list(options)
        line = random.choice(choices)
        _last[key] = line
    return line.format(**values)
