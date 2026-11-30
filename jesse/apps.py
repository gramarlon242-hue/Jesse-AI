"""Curated Windows integrations and user-configured web workspaces."""

import os
import re
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .chrome import open_chrome


@dataclass(frozen=True)
class Integration:
    name: str
    description: str
    source: str
    guide: str
    web: str = ""
    desktop: bool = False
    configurable: bool = False
    aliases: tuple[str, ...] = ()


APPS = {
    "openhiggsfield": Integration(
        "OpenHiggsfield", "Beeld- en videostudio. Genereren vraagt een eigen platformsleutel.",
        "https://github.com/wide-trace/open-higgsfield", "https://github.com/wide-trace/open-higgsfield#readme",
        "https://openhiggsfield.ai/", configurable=True, aliases=("open higgsfield", "higgsfield")),
    "voicestudio": Integration(
        "VoiceStudio", "Lokale stemgeneratie en nasynchronisatie.",
        "https://github.com/debpalash/VoiceStudio", "https://github.com/debpalash/VoiceStudio/releases/latest",
        desktop=True, configurable=True, aliases=("voice studio",)),
    "openseo": Integration(
        "OpenSEO", "Zoekwoord- en SEO-onderzoek. SEO-data vraagt een eigen account of API-sleutel.",
        "https://github.com/every-app/open-seo", "https://openseo.so/",
        "https://app.openseo.so/", configurable=True, aliases=("open seo",)),
    "appflowy": Integration(
        "AppFlowy", "Notities, databases en gezamenlijke documenten.",
        "https://github.com/AppFlowy-IO/AppFlowy", "https://appflowy.com/download",
        "https://appflowy.com/app", desktop=True, configurable=True, aliases=("app flowy",)),
    "openwhispr": Integration(
        "OpenWhispr", "Dictatie naar tekst in Windows.",
        "https://github.com/OpenWhispr/openwhispr", "https://openwhispr.com/download",
        desktop=True, aliases=("openwisper", "openwhisper", "open whispr")),
    "openproject": Integration(
        "OpenProject", "Projectplanning en samenwerking via je eigen server.",
        "https://github.com/opf/openproject", "https://www.openproject.org/docs/installation-and-operations/",
        configurable=True, aliases=("open project",)),
    "caldiy": Integration(
        "Cal.diy", "Afspraken plannen via je eigen Cal.diy-server.",
        "https://github.com/calcom/cal.diy", "https://github.com/calcom/cal.diy#readme",
        configurable=True, aliases=("cal.diy", "cal diy")),
    "chatwoot": Integration(
        "Chatwoot", "Gedeelde inbox voor klantgesprekken.",
        "https://github.com/chatwoot/chatwoot", "https://www.chatwoot.com/docs/self-hosted",
        "https://app.chatwoot.com/", configurable=True, aliases=("chatwood", "chat woot", "chat wood")),
    "cap": Integration(
        "Cap", "Scherm, microfoon en camera opnemen in Windows.",
        "https://github.com/CapSoftware/Cap", "https://cap.so/download", desktop=True),
}

ALIASES = {name.casefold(): key for key, app in APPS.items() for name in (key, app.name, *app.aliases)}


def app_address(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\s\\<>"\x00-\x1f\x7f]', value):
        raise ValueError("Vul een geldig HTTP- of HTTPS-adres in.")
    parts = urlsplit(value)
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port == 0):
        raise ValueError("Gebruik een HTTP- of HTTPS-adres zonder inloggegevens.")
    return parts.geturl()


def shortcuts():
    found = {}
    for variable in ("APPDATA", "ProgramData"):
        root = os.environ.get(variable)
        if not root:
            continue
        menu = Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for path in menu.rglob("*.lnk"):
            key = ALIASES.get(path.stem.casefold())
            if key and APPS[key].desktop and path.is_file():
                found.setdefault(key, path)
    return found


def configured(store, key):
    rows = store.query("SELECT value FROM settings WHERE key=?", "app:" + key)
    return rows[0]["value"] if rows else ""


def app_catalog(store):
    installed = shortcuts()
    return [
        {"id": key, "name": app.name, "description": app.description, "source": app.source, "guide": app.guide,
         "desktop": app.desktop, "installed": key in installed, "web": bool(app.web),
         "configurable": app.configurable, "address": configured(store, key)}
        for key, app in APPS.items()
    ]


def save_address(store, key, value):
    if not isinstance(key, str) or key not in APPS or not APPS[key].configurable:
        raise ValueError("Deze app heeft geen instelbaar webadres.")
    if value == "":
        store.write("DELETE FROM settings WHERE key=?", "app:" + key)
    else:
        store.write("INSERT OR REPLACE INTO settings VALUES(?,?)", "app:" + key, app_address(value))


def web_address(store, key):
    app = APPS[key]
    if address := configured(store, key):
        return app_address(address)
    if app.web:
        return app.web
    if app.configurable:
        raise ValueError(f"Voeg onder Apps het webadres van je {app.name}-server toe.")
    raise ValueError(f"Voor {app.name} kent Jesse alleen de Windows-app.")


def open_app(store, key, action="open", *, pointer=None):
    if not isinstance(key, str) or key not in APPS:
        raise ValueError("Onbekende app.")
    app = APPS[key]
    try:
        if action in ("guide", "source"):
            address = getattr(app, action)
        elif action == "open":
            address = configured(store, key)
            if address:
                address = app_address(address)
            elif app.desktop and (shortcut := shortcuts().get(key)):
                with pointer.during("launch") if pointer else nullcontext():
                    os.startfile(str(shortcut))
                return
            elif app.web:
                address = app.web
            elif app.desktop:
                raise ValueError(f"Installeer {app.name} via Apps. Jesse opent de app zodra deze in het Startmenu staat.")
            else:
                raise ValueError(f"Voeg onder Apps het webadres van je {app.name}-server toe.")
        else:
            raise ValueError("Onbekende appactie.")
        with pointer.during("chrome") if pointer else nullcontext():
            open_chrome(address)
    except OSError as exc:
        raise ValueError(f"Windows kon {app.name} niet openen.") from exc
