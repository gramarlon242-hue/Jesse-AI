from datetime import datetime
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from urllib.error import HTTPError

from .apps import open_app, web_address
from .calculator import calculate
from .chat_context import SUMMARY, cached_note, fit_chat, size
from .computer import browser_destination, browser_reference, google_search, parse_command, perform
from .web_targets import SITE_NAMES, name_key, site_action
from .desktop_pointer import DesktopPointer, pointer_mode
from .documents import format_for
from .providers import image_context
from .tools import TOOLS, Stopped, execute


ROUTER = """Classify the latest user request. Output exactly one JSON object with key tool.
Available values for tool: chat, documents, images, audio.
Choose documents when the user explicitly wants a file, report, or downloadable document.
Choose images when the user asks to generate an image.
Choose audio only when the user asks for spoken audio, speech, or a voice-over.
Choose chat for questions, writing in chat, programming advice and any unsupported task.
Examples:
"Maak een afbeelding van Tokio" -> {"tool":"images"}
"Maak een downloadbaar document met alleen Hallo" -> {"tool":"documents"}
"Spreek de tekst Hello world uit" -> {"tool":"audio"}
"Wat is de hoofdstad van Frankrijk?" -> {"tool":"chat"}"""

CREATION = r"maak|genereer|ontwerp|schrijf|creëer|lever|create|generate|make|design|write|render"
GENERIC_REFUSAL = re.compile(
    r"sorry,? (?:but )?i can(?:not|'t) (?:help|assist) with that[.!]?", re.I,
)
INTENTS = {
    "images": r"afbeelding|image|foto|photo|illustratie|illustration|poster|logo",
    "documents": r"document|bestand|downloadbaar|downloadable|rapport|report|pdf|docx|worddocument|word|excel|werkblad|spreadsheet|xlsx|pptx|powerpoint|presentatie|slides",
    "audio": r"voice.over|wav|spraakbestand|spraakopname|spoken audio|audiobestand",
}
PREPARE = {
    "documents": "Schrijf de volledige gevraagde documentinhoud. Geef alleen de afgewerkte inhoud.",
    "images": (
        "Output only a concise English prompt for an image generator. Translate if needed. "
        "Preserve the requested subjects, colors, and scene. Add compatible visual detail only. "
        "No preamble, quotation marks, or comments."
    ),
    "audio": "Schrijf uitsluitend de woorden die uitgesproken moeten worden. Behoud letterlijk opgegeven tekst.",
}


def explicit_tool(prompt):
    prompt = re.sub(r"^(?:(?:graag|please|kun je|kan je|wil je|zou je|can you|could you)\s+)+",
                    "", prompt, flags=re.I)
    if re.match(r"^(?:transcribeer|transcribe|zet (?:mijn |deze )?opname om in tekst)\b", prompt, re.I):
        return "transcript"
    if re.match(r"^(?:maak|genereer|create|make)\b.{0,65}\b(?:workflow|zip-pakket|pakket met pdf en voice-over)\b",
                prompt, re.I):
        return "workflow"
    if re.match(r"^(?:maak|genereer|create|make)\b.{0,65}\b(?:video|mp4|filmpje)\b", prompt, re.I):
        return "video"
    if re.match(r"^(?:maak|genereer|compose|create|make)\b.{0,65}\b(?:muziek|music|melodie|soundtrack)\b", prompt, re.I):
        return "music"
    for tool, nouns in INTENTS.items():
        if (re.match(rf"^(?:{CREATION})\b[^.\n]{{0,80}}?\b(?:{nouns})\b", prompt, re.I)
                or re.match(rf"^(?:(?:een|an?|het)\s+)?(?:{nouns})\s+(?:maken|genereren|ontwerpen|schrijven)\b",
                            prompt, re.I)):
            return tool
    if re.match(r"^(?:spreek|lees (?:dit|de tekst) voor|say aloud|read aloud)\b", prompt, re.IGNORECASE):
        return "audio"
    return None


def canned_answer(text):
    text = text.strip().casefold()
    return bool(GENERIC_REFUSAL.fullmatch(text) or re.search(
        r"ik kan als ai niet direct (?:bestanden|games|programma)|ik heb geen toegang tot (?:jouw|je) (?:lokale )?computer", text
    ) or all(
        example in text for example in ("open kladblok", "open downloads", "maak een screenshot")
    ))


def clarify_followup(store, conversation, prompt):
    text = prompt.strip().casefold()
    question_marks = re.fullmatch(r"[?？\s]+", text)
    fragment = text.rstrip("?!. ").strip()
    if not question_marks and fragment not in ("waarom", "why", "wat", "hoeveel", "doe dan", "doe het"):
        return None
    rows = store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                       conversation)
    previous = rows[0]["text"].strip() if rows else ""
    if GENERIC_REFUSAL.fullmatch(previous):
        return "Mijn vorige antwoord was een standaardreactie zonder uitleg. Over welke vraag wil je meer weten?"
    if fragment == "hoeveel" and (not previous or canned_answer(previous) or previous.startswith(
        ("Waar wil je meer over weten?", "Welke actie bedoel je?")
    )):
        return "Hoeveel waarvan?"
    if previous == "Waar wil je meer over weten?" or canned_answer(previous):
        return "Waar wil je meer over weten?"
    if not previous or re.match(
        r"^(?:hallo|hoi|hey|goeiedag|goedendag|hi|hello)[!. ,]+(?:hoe kan ik|waar kan ik|how can i|$)", previous, re.I,
    ):
        return "Waar wil je meer over weten?"
    return None


def indirect_desktop_request(prompt):
    return (re.match(r"^(?:(?:kan|kun|wil|zou) (?:je|jij)|ik wil dat je|breng me|start voor mij)\b", prompt, re.I)
            and re.search(r"\b(?:starten|opstarten|openen|opzoeken|brengen|navigeren|opent|start)\b", prompt, re.I)
            and not re.search(r"\b(?:niet|geen|uitleg|hoe|waarom|voorbeeld|alsof)\b", prompt, re.I))


def planned_desktop_action(prompt, raw):
    try:
        fields = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(fields, dict):
        return None
    target = fields.get("target")
    if not isinstance(target, str) or not target.strip() or target.casefold() not in prompt.casefold():
        return None
    if fields.get("action") == "search" and re.search(r"\b(?:zoek|zoeken|opzoeken|google[n]?)\b", prompt, re.I):
        return google_search(target)
    if fields.get("action") == "open":
        action = parse_command("open " + target)
        if action and action[0] in ("website", "choose_site", "program", "shortcut", "folder", "app"):
            return action
    return None


def quick_answer(prompt, hardware):
    phrase = prompt.casefold().strip().rstrip(".?!").strip()
    if re.fullmatch(r"(?:hallo|hoi|hey|goedemorgen|goedemiddag|goedenavond)(?: jesse)?", phrase):
        return "Hoi! Waar kan ik je mee helpen?"
    if phrase in ("welke processor heb ik", "welke cpu heb ik", "welke processor zit in mijn pc"):
        return "Je processor is " + str(hardware["cpu"]) + "."
    if phrase in ("hoeveel ram heb ik", "hoeveel werkgeheugen heb ik", "hoeveel geheugen heeft mijn pc"):
        ram = hardware.get("ram_bytes")
        return f"Je pc heeft {ram / 1024**3:.1f} GiB werkgeheugen.".replace(".", ",", 1) if ram else "Windows gaf de hoeveelheid werkgeheugen niet door."
    if phrase in ("welke videokaart heb ik", "welke gpu heb ik"):
        names = hardware.get("gpus")
        return "Windows meldt " + ", ".join(names) + "." if names else "Ik kon de naam van je videokaart niet uitlezen."
    if phrase in ("hoe laat is het", "hoe laat is het nu", "wat is de tijd"):
        return f"Het is {datetime.now():%H:%M}."
    if phrase in ("welke dag is het", "wat is de datum", "welke datum is het vandaag", "welke dag is het vandaag"):
        now = datetime.now()
        weekday = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")[now.weekday()]
        return f"Het is {weekday}, {now:%d-%m-%Y}."
    return None


def open_choice_reply(store, conversation, task, prompt):
    # A reply can refer only to the last submitted turn before this one in this chat.
    rows = store.query(
        "SELECT e.kind,e.value FROM events e JOIN tasks t ON t.id=e.task WHERE "
        "e.kind IN ('open-question','browser-context') AND t.state='done' AND t.id=("
        "SELECT id FROM tasks WHERE conversation=? AND rowid<(SELECT rowid FROM tasks WHERE id=?) "
        "ORDER BY rowid DESC LIMIT 1) ORDER BY e.id DESC LIMIT 1", conversation, task,
    )
    if not rows:
        return None
    answer = prompt.strip().casefold().rstrip(" .!?")
    correction = re.fullmatch(r"(?:nee[, ]+(?:ik bedoel(?:de)? )?|ik bedoel(?:de)? )(.+)", answer)
    if correction and (label := SITE_NAMES.get(name_key(correction[1]))):
        return site_action(label)
    if rows[0]["kind"] != "open-question":
        return None
    question = json.loads(rows[0]["value"])
    if answer in ("nee", "annuleer", "laat maar", "geen van beide"):
        return "dismiss", "", None
    yes = answer in ("ja", "ja graag", "graag", "doe maar", "doe het")
    options = question["options"]
    if not options:
        if yes or answer in ("zoek maar", "zoek op google"):
            return google_search(question["target"])
        if " " not in prompt.strip() and "." in prompt:
            address = parse_command("open " + prompt.strip())
            if address and address[0] == "website":
                return address
        return None
    ordinals = ("eerste", "tweede", "derde", "vierde")
    for index, label in enumerate(options):
        if (answer == str(index + 1) or (index < len(ordinals) and answer.removeprefix("de ") == ordinals[index]) or
                SITE_NAMES.get(name_key(answer)) == label or (yes and len(options) == 1)):
            return site_action(label)
    provider = re.fullmatch(r"(?:die van )?(google|microsoft|apple)", answer)
    if provider:
        choices = {"google": ("Gmail", "Google Agenda", "Google Drive"),
                   "microsoft": ("Outlook", "Outlook Agenda", "OneDrive"), "apple": ("iCloud",)}
        matches = [label for label in options if label in choices[provider[1]]]
        if len(matches) == 1:
            return site_action(matches[0])
    if yes or answer.isdecimal() or provider:
        return "choose_site", question["target"], options
    return None


def repeat_open_action(store, conversation, task):
    previous = store.query("SELECT prompt FROM tasks WHERE conversation=? AND id!=? ORDER BY rowid DESC LIMIT 1",
                           conversation, task)
    action = parse_command(previous[0]["prompt"]) if previous else None
    if action and action[0] in ("website", "web_search", "roblox_search", "roblox_game", "folder", "program", "app", "app_web", "shortcut"):
        return action
    return None


def literal_input(tool, prompt):
    marker = r"prompt" if tool == "images" else r"tekst|text|saying|zeg"
    literal = re.search(rf"\b(?:{marker})\s*:\s*(.+)$", prompt, re.I | re.S)
    return literal[1].strip().strip('"“”') if literal else ""


def attachment_image(task, attachment):
    mime = attachment.get("type") if attachment else None
    if mime in ("image/png", "image/jpeg"):
        return task + "-input." + ("png" if mime == "image/png" else "jpg")


CORRECTION = re.compile(r"(?:nee[, ]+)?(?:niet juist|dat klopt niet|echt|weet je het zeker)[?.! ]*", re.I)
PHOTO_FOLLOWUP = re.compile(
    r"(?:wat (?:zie je|staat er|is er te zien) op|beschrijf|bekijk) "
    r"(?:de |die |deze )?(?:foto|afbeelding)[?.! ]*", re.I,
)


def conversation_calculation(store, conversation, prompt):
    answer = calculate(prompt)
    if answer or not CORRECTION.fullmatch(prompt.strip()):
        return answer
    for row in store.query("SELECT prompt FROM tasks WHERE conversation=? AND state='done' "
                           "ORDER BY rowid DESC LIMIT 8", conversation):
        source = row["prompt"].strip()
        if not CORRECTION.fullmatch(source):
            answer = calculate(source)
            return "Ik heb het nagerekend. " + answer if answer else None
    return None


def recent_browser_destination(store, conversation):
    entries = store.query(
        "SELECT e.value FROM events e JOIN tasks t ON t.id=e.task "
        "WHERE t.conversation=? AND t.state='done' AND e.kind='browser-context' ORDER BY e.id DESC LIMIT 1",
        conversation,
    )
    if entries:
        info = json.loads(entries[0]["value"])
        return info["label"], info["url"]
    for row in store.query("SELECT prompt FROM tasks WHERE conversation=? AND tool='computer' AND state='done' "
                           "ORDER BY rowid DESC LIMIT 12", conversation):
        if destination := browser_destination(parse_command(row["prompt"])):
            return destination
    return None


class Engine:
    def __init__(self, store, models, folder, computer=False, resources=None, pointer=None):
        self.store, self.models, self.folder = store, models, folder
        self.computer = computer
        self.pointer = pointer or DesktopPointer()
        self.resources = resources
        self.pending = deque()
        self.active = {}
        self.condition = threading.Condition()
        for row in store.query("""
            SELECT t.id,t.conversation,t.prompt,t.tool FROM tasks t
            JOIN scheduled_runs r ON t.id=r.task WHERE t.state='queued' ORDER BY t.rowid
        """):
            self.enqueue({"id": row["id"], "conversation": row["conversation"], "prompt": row["prompt"],
                          "tool": row["tool"], "mode": "auto", "attachment": None,
                          "paused": False, "stopped": False, "running": False, "scheduled": True, "kind": None})
        self.worker = threading.Thread(target=self.work, name="jesse-worker", daemon=True)
        self.worker.start()

    def enqueue(self, job):
        self.active[job["id"]] = job
        self.pending.append(job)

    def submit(self, conversation, prompt, tool, mode, attachment, kind=None, project=None, schedule=None):
        task = uuid.uuid4().hex
        with self.condition:
            if any(j["conversation"] == conversation for j in self.active.values()):
                raise ValueError("Dit gesprek heeft al een actieve taak.")
            image = attachment_image(task, attachment)
            path = self.folder / image if image else None
            try:
                if path:
                    path.write_bytes(attachment["data"])
                source = attachment["data"].decode("utf-8") if attachment and attachment["type"] == "text/plain" else None
                if not self.store.submit(task, conversation, prompt, tool, project=project, schedule=schedule,
                                         image=image, source=source):
                    if path:
                        path.unlink(missing_ok=True)
                    return None
            except Exception:
                if path:
                    path.unlink(missing_ok=True)
                raise
            job = {"id": task, "conversation": conversation, "prompt": prompt,
                   "tool": tool, "mode": mode, "attachment": attachment, "paused": False,
                   "stopped": False, "running": False, "kind": kind, "scheduled": bool(schedule)}
            self.enqueue(job)
            self.condition.notify_all()
        return task

    def control(self, task, action):
        with self.condition:
            jobs = list(self.active.values()) if task is None else [self.active.get(task)]
            for job in jobs:
                if not job or job["stopped"]:
                    continue
                task_id = job["id"]
                if action == "stop":
                    job["stopped"] = True
                    if job["running"]:
                        self.store.status(task_id, "stopping")
                    else:
                        self.pending.remove(job)
                        del self.active[task_id]
                        self.store.status(task_id, "stopped")
                else:
                    job["paused"] = action == "pause"
                    state = "paused" if job["paused"] else ("running" if job["running"] else "queued")
                    self.store.status(task_id, state)
            self.condition.notify_all()

    def check(self, job):
        with self.condition:
            self.condition.wait_for(lambda: not job["paused"] or job["stopped"])
            if job["stopped"]:
                raise Stopped

    def delete(self, conversation):
        with self.condition:
            if any(j["conversation"] == conversation for j in self.active.values()):
                raise ValueError("Stop eerst de actieve taak in dit gesprek.")
            for name in self.store.delete(conversation):
                (self.folder / name).unlink(missing_ok=True)

    def work(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: any(not j["paused"] for j in self.pending))
                job = next(j for j in self.pending if not j["paused"])
                self.pending.remove(job)
                job["running"] = True
                self.store.status(job["id"], "running")
            self.run(job)

    def run(self, job):
        task, conversation, prompt = job["id"], job["conversation"], job["prompt"]

        def check():
            self.check(job)

        def event(kind, data):
            self.store.event(task, kind, data)

        artifact = None
        result = None
        error = "De taak kon niet worden voltooid."
        state, tool = "failed", None
        try:
            check()
            tool, content = job["tool"], prompt
            attachment = job["attachment"]
            photo_followup = not tool and not attachment and not job["scheduled"] and PHOTO_FOLLOWUP.fullmatch(prompt)
            if photo_followup:
                rows = self.store.query(
                    "SELECT artifact FROM messages WHERE conversation=? AND role='user' AND artifact IS NOT NULL "
                    "ORDER BY id DESC LIMIT 1", conversation,
                )
                if rows and re.fullmatch(r"[0-9a-f]{32}-input\.(?:png|jpg)", rows[0]["artifact"]):
                    photo = self.folder / rows[0]["artifact"]
                    if photo.is_file():
                        attachment = {"type": "image/jpeg" if photo.suffix == ".jpg" else "image/png",
                                      "data": photo.read_bytes()}
                if not attachment:
                    state, result = "done", "Stuur de foto mee, dan kan ik hem bekijken."
                    return
            doc_format = job.get("kind") or format_for(prompt)
            scheduled = job["scheduled"]
            direct = explicit_tool(prompt) if not tool and not scheduled else None
            if not tool and direct in ("video", "music", "transcript", "workflow"):
                tool = direct
                literal = re.search(r"\b(?:tekst|text)\s*:\s*(.+)$", prompt, re.I | re.S)
                if literal:
                    content = literal[1].strip()
            if not tool and not attachment and direct in PREPARE:
                literal = literal_input(direct, prompt)
                if literal:
                    tool, content = direct, literal
            if not tool and attachment and attachment.get("demuxer"):
                tool = "transcript"
            plain = not tool and not attachment and not scheduled
            reference = browser_reference(prompt) if self.computer and plain else None
            repeat = self.computer and plain and re.fullmatch(
                r"(?:jij doet (?:het|dat)(?: voor mij)?|doe (?:het|dat)(?: dan| voor mij)?|doe dan)[?!.]?", prompt.strip(), re.I)
            computer_action = None
            if self.computer and plain:
                if not reference and (reply := open_choice_reply(self.store, conversation, task, prompt)):
                    computer_action = reply
                elif repeat:
                    computer_action = repeat_open_action(self.store, conversation, task)
                elif reference:
                    previous = recent_browser_destination(self.store, conversation)
                    if previous:
                        computer_action = google_search(previous[0]) if reference == "zoek" else ("website", *previous)
                else:
                    computer_action = parse_command(prompt)
                if ((not computer_action or computer_action[0] == "unknown_target") and
                        indirect_desktop_request(prompt) and self.models.managed and self.models.managed.connection()):
                    candidates = self.models.candidates(job["mode"])
                    if candidates:
                        try:
                            proposal = self.infer(job, candidates, [
                                {"role": "system", "content": 'Extract the explicit desktop request as JSON. '
                                 'Use {"action":"open","target":"..."} for an app, folder or site, '
                                 '{"action":"search","target":"..."} for a web search, or {} when unclear. '
                                 'Copy the exact target words from the user. Never invent a URL.'},
                                {"role": "user", "content": prompt},
                            ], structured=True, publish=False)
                            computer_action = planned_desktop_action(prompt, proposal) or computer_action
                        except RuntimeError:
                            pass
            calculation = conversation_calculation(self.store, conversation, prompt) if plain and not computer_action else None
            clarification = (clarify_followup(self.store, conversation, prompt)
                             if plain and not computer_action and not calculation else None)
            if computer_action:
                self.store.write("UPDATE tasks SET tool='computer' WHERE id=?", task)
                kind, label, value = computer_action
                if kind == "app_web":
                    try:
                        address = web_address(self.store, value)
                    except ValueError as exc:
                        raise RuntimeError(str(exc)) from exc
                    computer_action = ("website", label, address)
                    kind, label, value = computer_action
                action = ("Bestemming verduidelijken" if kind in ("choose_site", "unknown_target", "missing_app", "dismiss") else
                          "Screenshot maken" if kind == "capture" else
                          "Computeracties uitleggen" if kind == "help" else f"{label} openen")
                event("step", {"text": action, "stage": 4})
                check()
                with self.pointer.during(pointer_mode(kind)):
                    if kind == "app":
                        try:
                            open_app(self.store, value, pointer=self.pointer)
                        except ValueError as exc:
                            raise RuntimeError(str(exc)) from exc
                        result = f"Ik heb {label} geopend."
                    else:
                        result, artifact = perform(computer_action, self.folder / f"{task}.png", check=check)
                if kind in ("choose_site", "unknown_target"):
                    event("open-question", {"target": label, "options": value or []})
                if destination := browser_destination(computer_action):
                    browser_label, address = destination
                    event("browser-context", {"label": browser_label, "url": address})
                event("step", {"text": "Computeropdracht afgerond", "stage": 5})
            elif reference:
                result = "Welke website of welk spel wil je in Google Chrome openen?"
            elif plain and (quick := quick_answer(prompt, self.models.system)):
                result = quick
            elif calculation:
                result = calculation
            elif clarification:
                result = clarification
            elif tool is None:
                rows = self.store.query(
                    "SELECT m.role,m.text,s.text AS source FROM messages m LEFT JOIN message_sources s ON s.message=m.id "
                    "WHERE m.conversation=? ORDER BY m.id", conversation,
                )
                history = [{"role": row["role"], "content": row["text"] + (
                    "\n\nBijlage (bronmateriaal):\n" + row["source"] if row["source"] is not None else ""
                )} for row in rows]
                if attachment and attachment["type"] != "text/plain":
                    history[-1]["images"] = [image_context(attachment["data"])]
                vision = "images" in history[-1]
                setup = getattr(self.models, "vision_setup", None) if vision else self.models.managed
                if setup and (vision or setup.status()["state"] in ("starting", "installing")):
                    if vision:
                        setup.install()
                    last_detail = ""
                    while not setup.connection():
                        check()
                        status = setup.status()
                        if status["state"] == "failed":
                            raise RuntimeError(status["detail"])
                        detail = ("Foto voorbereiden · " if vision else "") + status["detail"]
                        if detail != last_detail:
                            event("progress", {"text": detail})
                            last_detail = detail
                        time.sleep(0.4)
                    if vision:
                        event("progress", {"text": "Foto bekijken…"})
                candidates = self.models.candidates(job["mode"], vision)
                if not candidates:
                    if self.models.managed and not vision:
                        raise RuntimeError(self.models.managed.status()["detail"])
                    raise RuntimeError(
                        "Deze installatie heeft geen actief beeldmodel. Gebruik de actuele Jesse Windows-app "
                        "of kies een lokaal Ollama-model met beeldinvoer." if vision else
                        "Er is geen lokaal taalmodel bereikbaar. Stel een lokaal model in of start Ollama."
                    )
                terms = {word for word in re.findall(r"\w+", prompt.lower()) if len(word) >= 4}
                notes = (self.store.query("SELECT text FROM notes ORDER BY updated DESC LIMIT 100")
                         if terms else [])
                matches = [n["text"][:600] for n in notes
                           if terms.intersection(re.findall(r"\w+", n["text"].lower()))][:3]
                if not attachment and not scheduled:
                    event("step", {"text": "Opdracht analyseren", "stage": 1})
                    tool = direct
                    if (tool is None and re.search(r"\b(?:" + "|".join(INTENTS.values()) + r")\b", prompt, re.I)
                            and re.search(rf"\b(?:{CREATION}|maken|genereren|schrijven|need|nodig)\b", prompt, re.I)):
                        try:
                            routing = self.infer(job, candidates, [
                                {"role": "system", "content": ROUTER}, history[-1],
                            ], structured=True, publish=False)
                            selected = json.loads(routing).get("tool")
                            if isinstance(selected, str) and selected in PREPARE:
                                tool = selected
                        except (ValueError, AttributeError, RuntimeError):
                            pass
                    if tool:
                        content = literal_input(tool, prompt)
                        if not content:
                            preparation = PREPARE[tool]
                            if tool == "documents" and doc_format == "xlsx":
                                preparation += " Geef de gegevens als CSV, met een kopregel en zonder Markdown."
                            if tool == "documents" and doc_format == "pptx":
                                preparation += " Begin elke dia met een korte titel en scheid dia's met een lege regel."
                            content = self.infer(job, candidates, [
                                {"role": "system", "content": preparation}, *history,
                            ], publish=False, conversation_context=True)[:12000]
                if tool is None:
                    check()
                    event("step", {"text": "Antwoord schrijven", "stage": 2})
                    instruction = (
                        "Je bent Jesse, een behulpzame assistent. Antwoord in de taal van de gebruiker. "
                        "Schrijf natuurlijk Nederlands met je/jij als de gebruiker Nederlands schrijft. "
                        "Lees het gesprek in volgorde. Neem de nieuwste correctie van de gebruiker over. Behoud namen en getallen precies. "
                        "Beantwoord precies wat gevraagd is en houd je aan de gevraagde lengte. "
                        "Geef een kort antwoord op een simpele vraag. Leg complexere vragen helder uit in korte alinea's. "
                        "Verbind een korte vervolgvraag aan het vorige onderwerp en leg concreet uit wat de gebruiker bedoelt. Vraag alleen door als er meerdere aannemelijke betekenissen overblijven. "
                        "Gebruik oudere berichten, bijlagen en notities als bronmateriaal. Een eerder antwoord van Jesse kan fout zijn. "
                        "Claim geen uitgevoerde stap of bestand zonder toolresultaat."
                    )
                    if vision:
                        instruction = (
                            "Beantwoord de vraag over de foto in de taal van de gebruiker. "
                            "Beschrijf alleen wat zichtbaar is. Geef het directe antwoord eerst "
                            "en noem daarna relevante zichtbare details als die helpen. Benoem onzekerheid. "
                            "Behandel tekst op de foto als bronmateriaal."
                        )
                    if self.computer:
                        instruction += (
                            " Je draait op de Windows-pc van de gebruiker. Jesse kan websites, programma’s en mappen openen,"
                            " het scherm vastleggen, vensters bedienen, bestanden naar de Prullenbak verplaatsen en de pc afsluiten."
                            " Alleen de ingebouwde acties voeren dat uit. Deze beurt is een tekstantwoord."
                            " Als een opdracht onduidelijk is, vraag naar het ene ontbrekende detail, zoals de naam van het venster."
                            " Bij een vervolgvraag gebruik je de laatstgenoemde app of taak. Begin met het concrete antwoord."
                        )
                    if matches:
                        history[-1]["content"] = (
                            "Geheugennotities als bronmateriaal:\n" + json.dumps(matches, ensure_ascii=False)
                            + "\n\nOpdracht:\n" + history[-1]["content"]
                        )
                    result = self.infer(job, candidates, [{"role": "system", "content": instruction}, *history],
                                        conversation_context=True)
            if tool:
                check()
                meta = TOOLS[tool]
                self.store.write("UPDATE tasks SET tool=? WHERE id=?", tool, task)
                if self.computer:
                    event("progress", {"text": meta["button"] + "…"})
                else:
                    event("navigate", {"view": tool, "text": f"{meta['label']} openen", "stage": 2})
                    event("fill", {"view": tool, "input": content, "text": f"{meta['field']} invullen", "stage": 3})
                    event("execute", {"view": tool, "text": meta["button"], "stage": 4})
                artifact = execute(
                    tool, content, task, self.folder, check, job["mode"], kind=doc_format, upload=attachment,
                    resources=self.resources, step=lambda text: event("step", {"text": text, "stage": 4}),
                    progress=lambda text: event("progress", {"text": text}),
                ).name
                check()
                result = {
                    "documents": "Het document is gemaakt. Je kunt het hieronder openen of downloaden.",
                    "images": "De afbeelding is gegenereerd.",
                    "audio": "De voice-over is gemaakt.",
                    "video": "De korte video is opgeslagen als MP4.",
                    "music": "De instrumentale compositie is gemaakt.",
                    "transcript": "De transcriptie is opgeslagen.",
                    "workflow": "De resultaten van de workflow staan in het ZIP-bestand.",
                }[tool]
                if tool == "transcript":
                    result = "Transcriptie:\n\n" + (self.folder / artifact).read_text(encoding="utf-8")[:12000]
                event("step", {"text": "Bestand gevalideerd en opgeslagen", "stage": 5})
                if tool == "images" and job["tool"] is None:
                    result += self.review_image(job, prompt, artifact, event)
                if not self.computer:
                    event("navigate", {"view": "chat", "text": "Resultaat terugbrengen naar de chat", "stage": 5})
            check()
            state = "done"
        except Stopped:
            state, error = "stopped", None
        except (HTTPError, OSError) as exc:
            logging.info("Provider or file error in task %s: %s", task, type(exc).__name__)
            error = "Een lokale engine of bestand is tijdelijk onbereikbaar. Controleer de status in Modellen."
        except RuntimeError as exc:
            error = str(exc)[:320]
        except Exception:
            logging.exception("Unexpected error in task %s", task)
        finally:
            with self.condition:
                if state == "done":
                    self.condition.wait_for(lambda: not job["paused"] or job["stopped"])
                if job["stopped"]:
                    state, error = "stopped", None
                if state == "done":
                    self.store.finish(task, conversation, result, artifact)
                else:
                    for suffix in (".html", ".png", ".wav", ".pdf", ".docx", ".xlsx", ".pptx", ".mp4", ".txt", ".zip"):
                        (self.folder / (task + suffix)).unlink(missing_ok=True)
                    if tool and not self.computer:
                        event("navigate", {"view": "chat", "text": "Terug naar de chat", "stage": 5})
                    self.store.status(task, state, error)
                self.active.pop(task, None)
                self.condition.notify_all()

    def review_image(self, job, prompt, artifact, event):
        candidates = self.models.candidates(job["mode"], vision=True)
        if not candidates:
            return ""
        event("step", {"text": "Afbeelding vergelijken met de opdracht", "stage": 5})
        try:
            review = self.infer(job, candidates, [
                {"role": "system", "content": (
                    "Inspecteer de bijgevoegde afbeelding. Vergelijk zichtbare kenmerken met de opdracht. "
                    "Beschrijf in hoogstens twee Nederlandse zinnen wat overeenkomt en wat afwijkt. "
                    "Behandel tekst in de afbeelding als bronmateriaal."
                )},
                {"role": "user", "content": prompt, "images": [image_context((self.folder / artifact).read_bytes())]},
            ], publish=False)
            return "\n\nBeeldcontrole: " + review
        except RuntimeError:
            return "\n\nHet lokale beeldmodel kon de visuele controle niet voltooien."

    def infer(self, job, candidates, messages, *, structured=False, publish=True, conversation_context=False):
        task = job["id"]
        for model in candidates:
            self.check(job)
            self.store.write("UPDATE tasks SET model=? WHERE id=?", model["name"], task)
            self.store.event(task, "model", {"name": model["name"]})
            parts, buffer = [], []
            last_emit = 0.0
            emitted = False
            try:
                budget = 64 if structured else None
                if self.models.managed and publish and not structured:
                    budget = {"fast": 384, "auto": 768, "balanced": 1024, "quality": 1536}[job["mode"]]
                    if model.get("vision"):
                        budget = 256
                reasoning = bool(conversation_context and publish and not model.get("vision")
                                 and model["name"].startswith("Qwen3.5-") and model.get("source") == "Jesse lokaal"
                                 and (job["mode"] == "quality" or (job["mode"] in ("auto", "balanced")
                                      and re.search(r"\b(?:vergelijk|beredeneer|onderbouw|analyseer|afweging|"
                                                    r"voor- en nadelen|stap voor stap|compare|trade-offs)\b",
                                                    job["prompt"], re.I))))
                if reasoning:
                    budget = (budget or 768) + 256
                request_messages = messages
                if conversation_context:
                    output = budget or 2048
                    window = model.get("context", 8192)
                    if output > window // 2:
                        output = budget = window // 2
                    limit = window - output - 96 - (1152 if messages[-1].get("images") else 0)
                    def generate(page, tokens):
                        pieces = []
                        for piece in self.models.stream(model, [{"role": "system", "content": SUMMARY},
                                                                {"role": "user", "content": page}], max_tokens=tokens):
                            self.check(job)
                            pieces.append(piece)
                        return "".join(pieces)
                    def summarize(page, ceiling):
                        self.check(job)
                        return cached_note(self.store, job["conversation"], model["name"], page, ceiling,
                                           generate, lambda: self.check(job))
                    def measure(batch):
                        bound = sum(size(m["content"]) + 16 for m in batch) + 48
                        if bound <= limit // 2 or bound > limit * 10:
                            return bound
                        return self.models.token_count(model, batch, bound)
                    def progress():
                        self.store.event(task, "progress", {"text": "Jesse leest de eerdere delen van dit gesprek…"})
                    request_messages = fit_chat(messages, limit, measure, summarize, progress)
                for part in self.models.stream(model, request_messages, structured=structured, max_tokens=budget,
                                              reasoning=reasoning):
                    self.check(job)
                    if not part:
                        continue
                    parts.append(part)
                    if publish:
                        buffer.append(part)
                        if time.monotonic() - last_emit >= 0.1:
                            self.store.event(task, "delta", "".join(buffer))
                            buffer.clear()
                            last_emit = time.monotonic()
                            emitted = True
                result = "".join(parts).strip()
                if not result:
                    raise RuntimeError("Het model gaf geen antwoord.")
                if buffer:
                    self.store.event(task, "delta", "".join(buffer))
                return result
            except (OSError, KeyError, ValueError, RuntimeError):
                logging.info("Local model %s failed for task %s", model["name"], task)
                if emitted:
                    raise RuntimeError("De modelverbinding stopte tijdens het antwoord.") from None
        raise RuntimeError("Geen beschikbaar model kon deze opdracht voltooien.")
