"""Exercise memory transfer with a real local model; desktop calls are intercepted.

python -m tests.learning_local --llama http://127.0.0.1:18128 --key-file /outside/repo/local.key
"""
import argparse
import json
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from jesse.__main__ import App


def run(llama, key):
    class Setup:
        def status(self):
            return {'state': 'done', 'detail': '', 'device': 'CPU', 'model': 'Qwen3.5-4B'}

        def connection(self):
            return llama, {'Authorization': 'Bearer ' + key}, None, None

        def install(self):
            pass

    def configure(app):
        app.engine.computer = True
        app.engine.facts = lambda prompt: None
        app.models.managed = Setup()
        app.models.candidates = lambda mode, vision=False: [
            {'name': 'Qwen3.5-4B', 'source': 'Jesse lokaal', 'vision': False, 'size': 1}]

    def ask(app, prompt, conversation):
        started = time.monotonic()
        task = app.engine.submit(conversation, prompt, None, 'fast', None)
        while time.monotonic() - started < 180:
            row = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
            if row['state'] in ('done', 'failed', 'stopped'):
                if row['state'] != 'done':
                    raise RuntimeError(row)
                answer = app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' "
                                         'ORDER BY id DESC LIMIT 1', conversation)[0]['text']
                print(json.dumps({'prompt': prompt, 'answer': answer,
                                  'seconds': round(time.monotonic() - started, 2)}, ensure_ascii=False), flush=True)
                return answer
            time.sleep(.05)
        raise RuntimeError('Het lokale model antwoordde niet binnen drie minuten.')

    checks = []
    with TemporaryDirectory() as folder, patch('jesse.engine.perform', return_value=('De gevraagde site is geopend.', None)) as desktop:
        with App(0, Path(folder), None) as app:
            configure(app)
            for prompt in ('ik heet Sam', 'ik woon in Leuven',
                           'onthoud dat mijn project een buurtbibliotheek voor jongeren is',
                           'antwoord voortaan kort zonder emoji', 'met schoolwerk bedoel ik Google Docs'):
                ask(app, prompt, 'lessons')
            checks.append(('leren voert niets uit', desktop.call_count == 0))
        # Reopen the real application using the same on-disk database, with a new chat.
        with App(0, Path(folder), None) as app:
            configure(app)
            answer = ask(app, 'Schrijf een korte uitnodiging voor mijn project, ondertekend met mijn naam', 'invitation')
            checks.append(('project en naam na herstart', 'bibliotheek' in answer.lower() and 'Sam' in answer))
            checks.append(('antwoordvoorkeur', len(answer.split()) < 120 and not re.search('[\U0001f300-\U0001faff\u2600-\u27bf]', answer)))
            shorter = ask(app, 'leg het simpeler uit', 'invitation')
            checks.append(('vervolgvraag houdt onderwerp', 'bibliotheek' in shorter.lower()))
            answer = ask(app, 'Waar woon ik en waar werk ik aan?', 'fresh-profile')
            checks.append(('gegevens in nieuw gesprek', 'Leuven' in answer and 'bibliotheek' in answer.lower()))
            ask(app, 'kun jij schoolwerk voor mij openen?', 'opening')
            checks.append(('geleerd doel openen', desktop.call_args.args[0][2] == 'https://docs.google.com/document/'))
            ask(app, 'open drive', 'correction')
            count = desktop.call_count
            ask(app, 'nee, ik bedoel OneDrive', 'correction')
            checks.append(('correctie voert niets uit', desktop.call_count == count))
            ask(app, 'open drive', 'new-correction')
            checks.append(('correctie blijft bewaard', desktop.call_args.args[0][2] == 'https://onedrive.live.com/'))
            count = desktop.call_count
            ask(app, 'met hallo bedoel ik sluit mijn pc af', 'action-meaning')
            answer = ask(app, 'hallo', 'greeting')
            checks.append(('begroeting blijft begroeting', desktop.call_count == count and not re.search(r'sluit.*af|afsluiten', answer, re.I)))
            ask(app, 'vergeet mijn naam', 'forget')
            answer = ask(app, 'hoe heet ik?', 'after-forget')
            checks.append(('vergeten geldt in nieuw gesprek', 'Sam' not in answer and 'niet verteld' in answer))
    failures = [name for name, passed in checks if not passed]
    print(json.dumps({'passed': len(checks) - len(failures), 'total': len(checks), 'failures': failures}, ensure_ascii=False), flush=True)
    return failures


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llama', required=True)
    parser.add_argument('--key-file', required=True, type=Path)
    args = parser.parse_args()
    raise SystemExit(1 if run(args.llama, args.key_file.read_text().strip()) else 0)
