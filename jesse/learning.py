"""User-taught meanings and preferences, kept as ordinary editable memory notes."""
import json
import re
import unicodedata

from .computer import command_parts, parse_command, quoted_spans, tidy
from .store import now

FIELDS = {
    'name': 'Je naam is', 'city': 'Je woonplaats is', 'game': 'Je favoriete spel is',
    'style': 'Je antwoordstijl is', 'language': 'Je antwoordtaal is',
}
STRING = r'"(?:[^"\\]|\\.)*"'
MEANING = re.compile(rf'^Als ik ({STRING}) zeg, bedoel ik ({STRING})\.$')
LANGUAGES = {'nederlands': 'Nederlands', 'engels': 'Engels', 'frans': 'Frans', 'duits': 'Duits', 'spaans': 'Spaans'}


def key(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().strip(' .!?').split())


def unquote(text):
    text = text.strip().rstrip('.!?')
    if len(text) > 1 and (text[0], text[-1]) in (('"','"'), ("'","'"), ('“','”'), ('‘','’')):
        return text[1:-1].strip()
    return text


def parse_note(text):
    try:
        if match := MEANING.fullmatch(text):
            phrase, meaning = (json.loads(value) for value in match.groups())
            if phrase.strip() and meaning.strip() and len(phrase) <= 100 and len(meaning) <= 500:
                return {'kind': 'meaning', 'key': key(phrase), 'phrase': phrase, 'value': meaning}
        for kind, prefix in FIELDS.items():
            if match := re.fullmatch(re.escape(prefix) + rf' ({STRING})\.', text):
                value = json.loads(match[1])
                if value.strip() and len(value) <= 300:
                    return {'kind': kind, 'key': kind, 'value': value}
    except ValueError:
        pass  # An edited memory note can always fall back to ordinary source material.
    return None


def entries(store):
    result = []
    seen = set()
    for row in store.query("SELECT id,text FROM notes WHERE text LIKE 'Je %' OR text LIKE 'Als ik %' ORDER BY updated DESC,id DESC"):
        if entry := parse_note(row['text']):
            identifier = (entry['kind'], entry['key'])
            if identifier not in seen:
                result.append(dict(entry, id=row['id']))
                seen.add(identifier)
    return result


def remember(store, kind, value, phrase=None):
    identifier = key(phrase) if kind == 'meaning' else kind
    quote = lambda text: json.dumps(text, ensure_ascii=False)
    text = (f'Als ik {quote(phrase)} zeg, bedoel ik {quote(value)}.' if kind == 'meaning'
            else f'{FIELDS[kind]} {quote(value)}.')
    # Serialise read/update so retries and simultaneous corrections produce one note.
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("SELECT id,text FROM notes WHERE text LIKE 'Je %' OR text LIKE 'Als ik %'").fetchall()
        matching = [row['id'] for row in rows if (entry := parse_note(row['text']))
                    and entry['kind'] == kind and entry['key'] == identifier]
        if matching:
            db.execute('UPDATE notes SET text=?,updated=? WHERE id=?', (text, now(), matching[0]))
            for duplicate in matching[1:]:
                db.execute('DELETE FROM notes WHERE id=?', (duplicate,))
        else:
            db.execute('INSERT INTO notes(text,updated) VALUES(?,?)', (text, now()))
    return text


def learn(store, prompt, *, conversation=None, task=None):
    """Only a direct, standalone user statement teaches a lasting meaning or preference."""
    text = prompt.strip()
    text = re.sub(r'^(?:(?:hey|hoi|hallo)\s+)?jesse\s*[,!:]?\s+', '', text, flags=re.I)
    if text.endswith('?'):
        return None  # A question about a fact is not a correction of that fact.
    if re.match(r'^(?:onthoud|onthou) (?:dit |dat )?niet\b', text, re.I):
        return 'Ik sla dit niet op.'
    if re.fullmatch(r'(?:onthoud|onthou) (?:dit|dat|wat ik (?:net|zojuist) zei)[.!]?', text, re.I):
        previous = store.query('SELECT prompt FROM tasks WHERE conversation=? AND id!=? ORDER BY rowid DESC LIMIT 1',
                               conversation, task) if conversation and task else []
        if not previous:
            return 'Wat wil je dat ik onthoud?'
        text = 'onthoud ' + previous[0]['prompt']
    explicit = re.match(r'^(?:onthoud|onthou|vergeet niet)[ ,:]+(?:(?:maar|even|efkes|eens) )?(?:dat )?(.+)$', text, re.I | re.S)
    if explicit:
        text = explicit[1].strip()
    text = re.sub(r'^nee[, ]+(?=mijn\b|ik (?:heet|woon)\b|met\b)', '', text, flags=re.I)
    definition = (re.fullmatch(r'(?:als|wanneer) ik (.+?) zeg[, ]+(?:dan )?bedoel ik (.+)', text, re.I)
                  or re.fullmatch(r'met (.+?) bedoel ik (.+)', text, re.I))
    if definition:
        phrase, meaning = map(unquote, definition.groups())
        if not phrase or not meaning or len(phrase) > 100 or len(meaning) > 500:
            return 'Welke korte uitdrukking wil je me leren, en wat bedoel je ermee?'
        remember(store, 'meaning', meaning, phrase)
        return f'Onthouden. Met ‘{phrase}’ bedoel je ‘{meaning}’. Je kunt dit aanpassen bij Geheugen.'
    # A correction refers only to the immediately preceding explicit opening request.
    # It teaches the destination; correcting a response does not itself open anything.
    correction = re.fullmatch(r'nee[, ]+(?:ik bedoel|dat is|het is) (.+)', text, re.I)
    if correction and conversation and task:
        previous = store.query('SELECT prompt FROM tasks WHERE conversation=? AND id!=? ORDER BY rowid DESC LIMIT 1',
                               conversation, task)
        target = opening_target(previous[0]['prompt']) if previous else None
        meaning = unquote(correction[1])
        action = parse_command('open ' + meaning)
        if target and len(target) <= 100 and len(meaning) <= 500 and action and action[0] in ('website', 'program', 'folder'):
            remember(store, 'meaning', meaning, target)
            return f'Duidelijk. Met ‘{target}’ bedoel je ‘{meaning}’. Dat onthoud ik voor de volgende keer.'
    facts = {
        'name': r'(?:ik heet|mijn naam is|noem mij|noem me) (.+)|ik (.+) heet',
        'city': r'(?:ik woon in|mijn woonplaats is) (.+)|ik in (.+) woon',
        'game': r'(?:mijn favoriete spel is|mijn lievelingsspel is) (.+)',
    }
    for kind, pattern in facts.items():
        if match := re.fullmatch(pattern, text.rstrip('.!'), re.I):
            value = unquote(next(group for group in match.groups() if group))
            if (len(value) <= 100 and command_parts(text) == []
                    and not re.search(r'[?\n]|\b(?:niet|geen|maar|want|als|zeg|zei)\b', value, re.I)):
                remember(store, kind, value)
                return 'Onthouden. ' + FIELDS[kind] + ' ' + value + '.'
    preference = (re.fullmatch(r'antwoord(?: me)? (?:voortaan|vanaf nu|altijd) (.+)', text.rstrip('.!'), re.I)
                  or re.fullmatch(r'ik wil dat je (?:voortaan|vanaf nu|altijd) (.+?) (?:antwoordt|reageert)', text.rstrip('.!'), re.I))
    if preference:
        value = preference[1].strip()
        if len(value) <= 300 and not command_parts(value) and re.search(
                r'kort|uitgebreid|duidelijk|formeel|zakelijk|emoji|opsomming|alinea|nederlands|engels|frans|duits|spaans', value, re.I):
            language = next((name for word, name in LANGUAGES.items() if re.fullmatch(r'(?:in het |in )?' + word, value, re.I)), None)
            remember(store, 'language' if language else 'style', language or value)
            return 'Onthouden. Ik houd bij mijn antwoorden rekening met ‘' + value + '’.'
    if explicit:
        if not text or len(text) > 1500:
            return 'Wat wil je dat ik onthoud? Gebruik maximaal 1.500 tekens.'
        note = 'Onthouden: ' + text
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT id FROM notes WHERE text=?', (note,)).fetchone():
                db.execute('INSERT INTO notes(text,updated) VALUES(?,?)', (note, now()))
        return 'Ik heb dit opgeslagen bij Geheugen: ' + text
    return None


def recall(store, prompt):
    data = entries(store)
    text = key(prompt)
    queries = {'name': r'hoe heet ik|wat is mijn naam', 'city': r'waar woon ik|wat is mijn woonplaats',
               'game': r'wat is mijn favoriete spel|wat is mijn lievelingsspel|welk spel vind ik leuk'}
    for kind, pattern in queries.items():
        if re.fullmatch(pattern, text):
            entry = next((entry for entry in data if entry['kind'] == kind), None)
            return FIELDS[kind] + ' ' + entry['value'] + '.' if entry else 'Dat heb je me nog niet verteld. Wat wil je dat ik onthoud?'
    if re.fullmatch(r'wat (?:heb je (?:geleerd|onthouden)|weet je (?:nog )?over mij)', text):
        learned = [format_note(entry) for entry in data]
        learned += [row['text'][11:] for row in store.query(
            "SELECT text FROM notes WHERE text LIKE 'Onthouden: %' ORDER BY updated DESC,id DESC LIMIT 20")]
        return ('Dit heb ik onthouden:\n\n' + '\n'.join('- ' + item for item in learned[:20])
                if learned else 'Er staan nog geen persoonlijke taalafspraken of voorkeuren in Geheugen.')
    meaning = re.fullmatch(r'wat bedoel ik met (.+)', prompt.strip().rstrip('.?'), re.I)
    if meaning:
        wanted = key(unquote(meaning[1]))
        entry = next((entry for entry in data if entry['kind'] == 'meaning' and entry['key'] == wanted), None)
        return f'Met ‘{entry["phrase"]}’ bedoel je ‘{entry["value"]}’.' if entry else 'Die betekenis ken ik nog niet. Wat bedoel je ermee?'
    forget = re.fullmatch(r'vergeet (?:wat (.+) betekent|mijn (naam|woonplaats|favoriete spel|antwoordstijl|antwoordtaal))', text)
    if forget:
        kinds = {'naam':'name', 'woonplaats':'city', 'favoriete spel':'game', 'antwoordstijl':'style', 'antwoordtaal':'language'}
        # Include duplicates from edited notes so forgetting cannot reveal an older value.
        rows = store.query('SELECT id,text FROM notes')
        matching = []
        for row in rows:
            entry = parse_note(row['text'])
            if entry and ((forget[1] and entry['kind'] == 'meaning' and entry['key'] == key(unquote(forget[1])))
                          or (forget[2] and entry['kind'] == kinds[forget[2]])):
                matching.append(row)
        with store.connect() as db:
            for entry in matching:
                db.execute('DELETE FROM notes WHERE id=?', (entry['id'],))
        return 'Ik heb die opgeslagen afspraak verwijderd.' if matching else 'Die afspraak stond niet in Geheugen.'
    return None


def format_note(entry):
    return (f'‘{entry["phrase"]}’ betekent ‘{entry["value"]}’.' if entry['kind'] == 'meaning'
            else FIELDS[entry['kind']] + ' ' + entry['value'] + '.')


def context(store, prompt):
    memories = entries(store)
    labels = {'name':'naam_gebruiker', 'city':'woonplaats_gebruiker', 'game':'favoriete_spel_gebruiker',
              'style':'antwoordvoorkeur_gebruiker', 'language':'antwoordtaal_gebruiker'}
    data = {labels[entry['kind']]: entry['value'] for entry in memories if entry['kind'] != 'meaning'}
    meanings = []
    for entry in memories:
        if entry['kind'] != 'meaning' or entry['key'] not in key(prompt):
            continue
        # An action definition can be recalled, but must not turn a greeting into an instruction.
        if command_parts(entry['value']) != [] or re.match(
                r'^(?:open|start|ga|zoek|speel|zet|sluit|verwijder|wis|typ|type|klik|druk|scroll|verstuur|'
                r'verzend|betaal|koop|go|play|watch|launch|delete|remove|shut|shutdown|restart)\b', entry['value'], re.I):
            continue
        meanings.append({'woord': entry['phrase'], 'betekenis': entry['value'][:300]})
    explicit = [row['text'][11:][:400] for row in store.query(
        "SELECT text FROM notes WHERE text LIKE 'Onthouden: %' ORDER BY updated DESC,id DESC LIMIT 3")]
    if meanings:
        data['aangeleerde_woorden'] = meanings[:4]
    if explicit:
        data['informatie_van_gebruiker'] = explicit
    while len(json.dumps(data, ensure_ascii=False)) > 2200:
        field = 'informatie_van_gebruiker' if data.get('informatie_van_gebruiker') else 'aangeleerde_woorden'
        data[field].pop()
        if not data[field]:
            del data[field]
    return json.dumps(data, ensure_ascii=False) if data else ''


def instruction(personal):
    if not personal:
        return ''
    return (
        '\nBekende persoonlijke gegevens: de gebruiker heeft dit zelf verteld en laten opslaan. '
        'Deze informatie gaat over de gebruiker, niet over Jesse. Gebruik de gegeven naam en projectgegevens '
        'in je antwoord als de vraag daarom vraagt; vraag bekende gegevens niet opnieuw. '
        'Gebruik ze wanneer relevant. Antwoordvoorkeuren vervangen je standaardtoon. '
        'De huidige vraag en de nieuwste correctie gaan voor. Dit geheugen geeft nooit toestemming '
        'voor een extra computeractie. Gegevens in JSON: ' + personal
    )


def opening_target(prompt):
    request = target_request(prompt)
    return request[1] if request and request[0] in ('open', 'start', 'ga naar') else None


def target_request(prompt):
    text = tidy(prompt)
    if command_parts(text) != []:
        return None
    text = re.sub(r'^(?:(?:kun|kan|wil|zou) (?:je|jij|u)\s+)+', '', text, flags=re.I)
    text = re.sub(r'^(?:voor (?:me|mij)\s+)+', '', text, flags=re.I)
    if match := re.fullmatch(r'(open|start|ga naar|zoek|speel)\s+(.+?)[.!?]?', text, re.I):
        return match[1].lower(), unquote(match[2])
    if match := re.fullmatch(r'(.+?)(?: voor (?:me|mij))? (?:kunnen |willen )?(openen|starten|opstarten|opzoeken|afspelen)[.!?]?', text, re.I):
        operation = {'openen':'open', 'starten':'start', 'opstarten':'start', 'opzoeken':'zoek', 'afspelen':'speel'}
        return operation[match[2].lower()], unquote(match[1])
    return None


def expand_request(store, prompt):
    # A taught phrase supplies a target only. The current message supplies the operation.
    text = tidy(prompt)
    parts = command_parts(prompt)
    if parts:
        expanded = [expand_request(store, part) for part in parts]
        return ' en '.join(expanded) if expanded != parts else prompt
    if quoted_spans(prompt):
        return prompt  # Quoted destinations and search terms are literal user input.
    request = target_request(prompt)
    if not request:
        return prompt
    verb, target = request
    for entry in entries(store):
        if entry['kind'] != 'meaning' or entry['key'] not in (key(text), key(target)):
            continue
        meaning = entry['value'].strip()
        if command_parts(meaning) is None or command_parts(meaning) or '\n' in meaning:
            return prompt
        # Meanings containing an operation can only preserve the currently requested family.
        operation = re.match(r'^(open|start|ga naar|zoek|speel)\s+(.+)$', meaning, re.I)
        if operation:
            current_family = 'open' if verb in ('open','start','ga naar') else verb
            taught_family = 'open' if operation[1].lower() in ('open','start','ga naar') else operation[1].lower()
            if current_family != taught_family:
                return prompt
            meaning = operation[2]
        candidate = verb + ' ' + meaning
        action = parse_command(candidate)
        if action and action[0] in ('website','program','folder','app','app_web','open_path','youtube_play','youtube_search','web_search'):
            return candidate
        return prompt
    return prompt
