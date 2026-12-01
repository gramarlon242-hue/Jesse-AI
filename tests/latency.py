"""Repeatable end-to-end benchmark with a running Qwen3.5-4B model.

python -m tests.latency --llama URL --key-file /outside/repo/local.key --output result.json
Use --cold-cache with a dedicated llama-server started with --slot-save-path DIR.
Web enrichment is disabled; desktop actions are intercepted. No real pc actions occur.
"""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from jesse import __version__
from jesse.__main__ import App
from jesse.learning import learn
from jesse.providers import read_json

CASES = [
    ('fixed_reply', 'Herhaal deze zin precies, zonder toevoegingen: "De kat slaapt op de bank."', 'fixed'),
    ('greeting', 'hallo', 'greeting'),
    ('explanation', 'Waarom is de lucht blauw?', 'explanation'),
    ('tips', 'Geef twee tips om mijn bureau opgeruimd te houden.', 'tips'),
    ('followup', 'korter graag', 'tips'),
    ('calculation', 'hoeveel is 44564 x 489465 x 4984654', 'calculation'),
    ('opening', 'open Gmail', 'opening'),
]


def run(base, key, cold_cache=False):
    if cold_cache:
        read_json(base, '/slots/0?action=erase', {}, headers={'Authorization': 'Bearer '+key})
    class Setup:
        def status(self):
            return {'state':'done','detail':'','device':'CPU','model':'Qwen3.5-4B'}
        def connection(self):
            return base, {'Authorization':'Bearer '+key}, 'Qwen3.5-4B', 2740937888
    rows=[]
    with TemporaryDirectory() as folder, patch('jesse.engine.perform', return_value=('Gmail is geopend.', None)):
        with App(0, Path(folder), None) as app:
            app.engine.computer=True
            app.engine.facts=lambda prompt:None
            app.models.managed=Setup()
            learn(app.store, 'ik heet Sam')
            original_event, original_stream=app.store.event, app.models.stream
            measurements={}
            def event(task, kind, value):
                if kind=='delta':
                    measurements.setdefault('first', time.monotonic())
                original_event(task, kind, value)
            def stream(model, messages, **options):
                measurements['calls']+=1
                measurements['input_chars']+=sum(len(row['content']) for row in messages)
                yield from original_stream(model, messages, **options)
            app.store.event, app.models.stream=event, stream
            for name,prompt,conversation in CASES:
                measurements.clear()
                measurements.update(calls=0,input_chars=0)
                started=time.monotonic()
                task=app.engine.submit(conversation,prompt,None,'auto',None)
                while time.monotonic()-started<180:
                    state=app.store.query('SELECT state,detail FROM tasks WHERE id=?',task)[0]
                    if state['state'] in ('done','failed','stopped'):
                        if state['state']!='done':
                            raise RuntimeError(state)
                        break
                    time.sleep(.01)
                else:
                    raise RuntimeError('Model response timed out')
                ended=time.monotonic()
                answer=app.store.query("SELECT text FROM messages WHERE conversation=? AND role='assistant' ORDER BY id DESC LIMIT 1",conversation)[0]['text']
                row={'case':name,'prompt':prompt,'answer':answer,
                     'first_output':round(measurements.get('first',ended)-started,3),
                     'total':round(ended-started,3),'model_calls':measurements['calls'],
                     'input_chars':measurements['input_chars']}
                rows.append(row)
                print(json.dumps(row,ensure_ascii=False),flush=True)
    return {'version':__version__,'model':'Qwen3.5-4B','mode':'auto','cold_cache':cold_cache,'results':rows}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--llama',required=True)
    parser.add_argument('--key-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cold-cache',action='store_true')
    args=parser.parse_args()
    report=run(args.llama,args.key_file.read_text().strip(),args.cold_cache)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
