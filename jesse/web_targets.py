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
    "YouTube": ("https://www.youtube.com/", ()),
    "Roblox": ("https://www.roblox.com/", ()),
    "GitHub": ("https://github.com/", ()),
    "Google": ("https://www.google.com/", ()),
}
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
