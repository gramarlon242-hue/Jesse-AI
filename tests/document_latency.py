"""Exercise real document questions with a running local model, recording honest CPU timings.

python -m tests.document_latency --llama URL --key-file FILE --output report.json
"""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from jesse import __version__
from jesse.__main__ import App
from jesse.document_input import MIMES
from jesse.documents import pdf, write_document


def run(base, key):
    class Setup:
        def status(self):
            return {'state': 'done', 'detail': '', 'device': 'CPU', 'model': 'Qwen3.5-4B'}

        def connection(self):
            return base, {'Authorization': 'Bearer ' + key}, 'Qwen3.5-4B', 2740937888

    results = []
    with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
        app.models.managed = Setup()
        app.engine.facts = lambda prompt: None
        calls = []
        original_stream = app.models.stream
        def stream(model, messages, **options):
            calls.append(sum(len(m['content']) for m in messages))
            yield from original_stream(model, messages, **options)
        app.models.stream = stream

        def question(name, conversation, prompt, attachment, required, forbidden=()):
            calls.clear()
            before = time.monotonic()
            task = app.engine.submit(conversation, prompt, None, 'auto', attachment)
            while time.monotonic() - before < 180:
                state = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
                if state['state'] in ('done', 'failed', 'stopped'):
                    break
                time.sleep(.01)
            if state['state'] != 'done':
                raise RuntimeError(state)
            answer = app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' ORDER BY id DESC LIMIT 1",
                                     conversation)[0]['text']
            row = {'case': name, 'seconds': round(time.monotonic()-before, 3), 'answer': answer,
                   'model_calls': len(calls), 'input_chars': sum(calls),
                   'pass': all(term.casefold() in answer.casefold() for term in required)
                           and not any(term.casefold() in answer.casefold() for term in forbidden)}
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

        source = pdf('FACTUUR\nKlant: Emma Peeters\nTotaal te betalen: 149,95 euro.\nVervaldatum: 12 december 2026.')
        question('pdf-bedrag', 'invoice', 'Wat is het totaalbedrag van deze factuur? Antwoord met alleen het bedrag.',
                 {'document': 'pdf', 'name': 'Factuur.pdf', 'type': MIMES['pdf'], 'data': source}, ['149,95'])
        question('pdf-vervolg', 'invoice', 'Voor wie is de factuur? Noem alleen de naam.', None, ['Emma', 'Peeters'])
        question('pdf-paginas', 'invoice', 'Hoeveel pagina’s heeft dit document?', None, ['1 pagina'])
        question('pdf-openen', 'invoice', 'open de bijlage', None, ['Hier is je document'])
        for kind, body, prompt, expected in (
            ('docx', 'Planning\nDe vergadering is donderdag om 14 uur.', 'Op welke dag is de vergadering?', ['donderdag']),
            ('xlsx', 'Product;Voorraad\nPotloden;37\nSchriften;12', 'Hoeveel potloden zijn er in voorraad?', ['37']),
            ('pptx', 'Project\nDe projectleider is Noor Janssens.', 'Wie is de projectleider?', ['Noor', 'Janssens']),
        ):
            path = Path(folder) / ('bron.' + kind)
            write_document(path, body)
            question(kind, kind, prompt, {'document': kind, 'name': path.name, 'type': MIMES[kind], 'data': path.read_bytes()},
                     expected, ('vandaag', 'vanavond', '2026', 'morgen') if kind == 'docx' else ())
        # A late section must be retrieved instead of silently dropping everything after the first page.
        long_text = '\n\n'.join('Onderdeel ' + str(i) + '\n' + 'Algemene projectinformatie. ' * 60 for i in range(20))
        long_text += '\n\nDe toegangscode is ZEBRA-42.'
        question('lange-pdf', 'long', 'Wat is de toegangscode? Noem alleen de code.',
                 {'document': 'pdf', 'name': 'Lang.pdf', 'type': MIMES['pdf'], 'data': pdf(long_text)}, ['ZEBRA-42'])
    return {'version': __version__, 'model': 'Qwen3.5-4B', 'results': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llama', required=True)
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = run(args.llama, args.key_file.read_text().strip())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    raise SystemExit(0 if all(row['pass'] for row in report['results']) else 1)
