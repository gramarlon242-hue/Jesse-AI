"""Recognize named web destinations without guessing domain names."""
import re
import unicodedata


def name_key(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s-]+", "", text)


# Names and aliases all resolve to the same fixed destination.
SITES = {
    "Google Drive": ("https://drive.google.com/", ("drive", "gdrive", "drive van google", "google schijf", "schijf van google")),
    "OneDrive": ("https://onedrive.live.com/", ("microsoft onedrive", "drive van microsoft")),
    "Dropbox": ("https://www.dropbox.com/", ()),
    "iCloud": ("https://www.icloud.com/", ("apple icloud",)),
    "Gmail": ("https://mail.google.com/", ("google mail",)),
    "Outlook": ("https://outlook.live.com/mail/", ("hotmail", "outlook mail")),
    "Google Agenda": ("https://calendar.google.com/", ("google calendar",)),
    "Outlook Agenda": ("https://outlook.live.com/calendar/", ("outlook calendar",)),
    "Google Docs": ("https://docs.google.com/document/", ("docs", "google documenten")),
    "Google Sheets": ("https://docs.google.com/spreadsheets/", ("sheets", "google spreadsheets")),
    "Google Slides": ("https://docs.google.com/presentation/", ("slides", "google presentaties")),
    "Google Maps": ("https://maps.google.com/", ("maps", "google kaarten")),
    "Google Foto’s": ("https://photos.google.com/", ("google photos", "google fotos", "google foto's")),
    "Google Meet": ("https://meet.google.com/", ("meet",)),
    "Google Classroom": ("https://classroom.google.com/", ("classroom",)),
    "Microsoft Teams": ("https://teams.microsoft.com/", ("teams",)),
    "WhatsApp Web": ("https://web.whatsapp.com/", ("whatsapp",)),
    "Spotify": ("https://open.spotify.com/", ()),
    "Discord": ("https://discord.com/app", ()),
    "YouTube": ("https://www.youtube.com/", ("yt", "you tube", "youtub")),
    "Roblox": ("https://www.roblox.com/", ()),
    "GitHub": ("https://github.com/", ()),
    "Google": ("https://www.google.com/", ()),
    # Streaming, video and music
    "Netflix": ("https://www.netflix.com/", ()),
    "Disney+": ("https://www.disneyplus.com/", ("disney plus", "disneyplus", "disney")),
    "Prime Video": ("https://www.primevideo.com/", ("amazon prime", "amazon prime video", "prime")),
    "Videoland": ("https://www.videoland.com/", ()),
    "NPO Start": ("https://npo.nl/start", ("npo", "npo start")),
    "Twitch": ("https://www.twitch.tv/", ()),
    "Kick": ("https://kick.com/", ()),
    "YouTube Music": ("https://music.youtube.com/", ("yt music", "youtube muziek")),
    "SoundCloud": ("https://soundcloud.com/", ()),
    # Social
    "TikTok": ("https://www.tiktok.com/", ("tik tok",)),
    "Instagram": ("https://www.instagram.com/", ("insta",)),
    "Facebook": ("https://www.facebook.com/", ("fb",)),
    "X": ("https://x.com/", ("twitter", "x.com")),
    "Snapchat": ("https://www.snapchat.com/web", ("snap",)),
    "Reddit": ("https://www.reddit.com/", ()),
    "Pinterest": ("https://www.pinterest.com/", ()),
    "LinkedIn": ("https://www.linkedin.com/", ()),
    "Telegram": ("https://web.telegram.org/", ("telegram web",)),
    "Messenger": ("https://www.messenger.com/", ("facebook messenger",)),
    # AI and tools
    "ChatGPT": ("https://chatgpt.com/", ("chat gpt", "openai")),
    "Claude": ("https://claude.ai/", ("claude ai",)),
    "Gemini": ("https://gemini.google.com/", ("google gemini",)),
    "Copilot": ("https://copilot.microsoft.com/", ("microsoft copilot",)),
    "Lovable": ("https://lovable.dev/", ()),
    "Canva": ("https://www.canva.com/", ()),
    "Figma": ("https://www.figma.com/", ()),
    "Google Translate": ("https://translate.google.com/", ("translate", "google vertalen", "vertaler")),
    "Wikipedia": ("https://nl.wikipedia.org/", ("wiki",)),
    "Speedtest": ("https://www.speedtest.net/", ("snelheidstest", "internet snelheid")),
    # Games
    "Fortnite": ("https://www.fortnite.com/", ()),
    "Minecraft": ("https://www.minecraft.net/", ()),
    "Steam": ("https://store.steampowered.com/", ()),
    "Epic Games": ("https://store.epicgames.com/", ("epic games store", "epic")),
    "Poki": ("https://poki.com/", ("poki spelletjes",)),
    "CrazyGames": ("https://www.crazygames.com/", ("crazy games",)),
    "Scratch": ("https://scratch.mit.edu/", ()),
    # School
    "Duolingo": ("https://www.duolingo.com/", ()),
    "Kahoot": ("https://kahoot.it/", ("kahoot!",)),
    # Shopping and news
    "Bol": ("https://www.bol.com/", ("bol.com", "bol com")),
    "Amazon": ("https://www.amazon.nl/", ()),
    "Marktplaats": ("https://www.marktplaats.nl/", ()),
    "Coolblue": ("https://www.coolblue.nl/", ()),
    "Zalando": ("https://www.zalando.nl/", ()),
    "Thuisbezorgd": ("https://www.thuisbezorgd.nl/", ()),
    "NU.nl": ("https://www.nu.nl/", ("nu nl", "nunl")),
    "NOS": ("https://nos.nl/", ("nos nieuws",)),
    "Buienradar": ("https://www.buienradar.nl/", ("weer", "het weer")),
}

# Well-known creators open their YouTube channel instead of a search page.
CHANNELS = {
    "MrBeast": ("MrBeast", ("mr beast", "mister beast")),
    "MrBeast Gaming": ("MrBeastGaming", ()),
    "PewDiePie": ("PewDiePie", ("pewdiepie",)),
    "IShowSpeed": ("IShowSpeed", ("speed", "ishowspeed")),
    "Mark Rober": ("MarkRober", ()),
    "Dude Perfect": ("DudePerfect", ()),
    "Sidemen": ("Sidemen", ()),
    "KSI": ("KSI", ()),
    "Enzo Knol": ("EnzoKnol", ()),
    "Dylan Haegens": ("DylanHaegens", ()),
    "Kwebbelkop": ("Kwebbelkop", ()),
}
for _label, (_handle, _aliases) in CHANNELS.items():
    SITES[_label + " op YouTube"] = (f"https://www.youtube.com/@{_handle}", (_label, *_aliases))
SITE_NAMES = {name_key(alias): label for label, (_, aliases) in SITES.items() for alias in (label, *aliases)}
CHOICES = {
    "mail": ("Gmail", "Outlook"), "email": ("Gmail", "Outlook"), "inbox": ("Gmail", "Outlook"),
    "agenda": ("Google Agenda", "Outlook Agenda"), "kalender": ("Google Agenda", "Outlook Agenda"),
    "cloud": ("Google Drive", "OneDrive", "iCloud", "Dropbox"),
}


def one_edit(a, b):
    """Accept one insertion, deletion, substitution or adjacent transposition."""
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    i = next((i for i, ch in enumerate(a) if ch != b[i]), len(a))
    if len(a) < len(b):
        return a[i:] == b[i + 1:]
    return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


def site_action(label):
    return "website", label, SITES[label][0]


def named_site(name, *, suggest=False):
    key = name_key(name)
    if label := SITE_NAMES.get(key):
        return site_action(label)
    options = CHOICES.get(key)
    if not options and suggest and 4 <= len(key) <= 36 and key.isalnum():
        options = tuple(dict.fromkeys(label for alias, label in SITE_NAMES.items()
                                      if len(alias) >= 4 and one_edit(key, alias)))
    if options:
        return "choose_site", name, options
    return None
