"""Operate the transport controls of the requested Spotify player on Windows."""
import re
import time

from . import installed
from .chrome import open_chrome


LABELS = {"next": "Volgend nummer", "previous": "Vorig nummer", "pause": "Pauzeren", "resume": "Hervatten"}
TRACK = r"(?:lied(?:je)?|nummer(?:tje)?|song|track)"


def request(text):
    """Match whole requests so that stories, negation and quoted instructions stay in chat."""
    text = text.casefold().rstrip(" .!?")
    text = re.sub(r"^(?:kan|kun|wil|zou) (?:je|jij) ", "", text)
    if "spotify" not in text.split():
        return None
    # Spotify can be named first, last or before the final separable verb.
    if text.startswith("op spotify "):
        text = text[len("op spotify "):]
    elif re.search(r" (?:op|in|via) spotify(?: (?:op|af|aan|zetten|afspelen|opzetten))?$", text):
        text = re.sub(r" (?:op|in|via) spotify\b", "", text, count=1)
    else:
        text = text.replace("spotify", "de muziek", 1)
    track = rf"(?:(?:zet|speel|draai|kies|neem|pak) )?(?:(?:een|het|de) )?(ander[e]?|volgend[e]?|vorig[e]?) {TRACK}(?: (?:op|af|aan|zetten|afspelen|opzetten))?"
    match = re.fullmatch(track, text)
    if match:
        direction = "previous" if match[1].startswith("vorig") else "next"
    elif re.fullmatch(rf"(?:sla|skip) (?:(?:dit|dit ene|het|dat|deze) )?{TRACK}(?: over)?", text):
        direction = "next"
    elif re.fullmatch(r"(?:pauzeer|pauzeer de muziek|de muziek pauzeren|zet de muziek op pauze)", text):
        direction = "pause"
    elif re.fullmatch(r"(?:hervat|hervat de muziek|de muziek hervatten|speel verder|speel de muziek verder)", text):
        direction = "resume"
    else:
        return None
    return "spotify", LABELS[direction], direction


def control(direction, automate, check):
    if direction not in LABELS:
        raise ValueError("Onbekende Spotify-bediening.")
    def inspect_player():
        check()
        return automate({"action": "spotify", "transport": direction})
    response = inspect_player()
    if response["state"] == "absent":
        if direction == "pause":
            return "Ik vond geen open Spotify-speler om te pauzeren."
        check()
        app = installed.find("Spotify", minimum=95)
        if app:
            installed.launch(app)
        else:
            open_chrome("https://open.spotify.com/")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            response = inspect_player()
            if response["state"] not in ("absent", "unavailable"):
                break
            time.sleep(0.35)
    state = response["state"]
    if state == "changed":
        return f"Spotify toont nu ‘{response['title']}’."
    if state == "clicked":
        return f"Ik heb in Spotify op ‘{response['label']}’ geklikt. Spotify heeft de nieuwe afspeelstatus nog niet bevestigd."
    if state == "ambiguous":
        return "Ik zie meerdere Spotify-spelers of afspeelknoppen. Zet de bedoelde speler op de voorgrond en probeer opnieuw."
    if state == "login":
        return "Spotify vraagt je om in te loggen. De speler staat open. Probeer de opdracht opnieuw zodra je ingelogd bent."
    if state == "already":
        return "Spotify staat al op pauze." if direction == "pause" else "Spotify speelt al."
    if state == "switched":
        return "Het Spotify-venster of de knop veranderde voordat ik kon klikken. Probeer de opdracht opnieuw."
    if state == "confirmed":
        return "Spotify staat op pauze." if direction == "pause" else "Spotify speelt verder."
    return f"Ik vind geen beschikbare knop ‘{LABELS[direction]}’ in Spotify. Staat er al een nummer in je wachtrij?"
