"""Regression checks for fast paths, source deadlines and GPU selection."""
import json
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from jesse import installed, knowledge, learning
from jesse.__main__ import App
from jesse.computer import prefer_installed
from jesse.desktop_setup import DETAILED, DesktopSetup, automatic_vulkan
from jesse.desktop_agent import direct_input, run_agent
from jesse.providers import Models, hardware
from jesse.store import Store
from jesse.tools import Stopped
from tests.test_desktop_agent import screen


def wait_task(app, task, expected='done'):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
        if state['state'] in ('done', 'failed', 'stopped'):
            if state['state'] != expected:
                raise AssertionError(state)
            return
        time.sleep(.01)
    raise AssertionError('Task did not finish')


class FastAnswers(TestCase):
    def test_generic_ability_and_habit_questions_do_not_start_the_desktop_planner(self):
        from jesse.engine import indirect_desktop_request, planned_desktop_action
        for prompt in ('speel jij ook fortnite?', 'kun jij games spelen?', 'kun je ook pdfs lezen?',
                       'kan jij bestanden openen?', 'gebruik jij vaak Gmail?'):
            self.assertFalse(indirect_desktop_request(prompt), prompt)
            self.assertIsNone(planned_desktop_action(prompt, json.dumps(
                {'action': 'open', 'target': 'fortnite' if 'fortnite' in prompt else 'Gmail', 'kind': 'app'})), prompt)

    def test_exact_repetition_and_thanks_do_not_need_a_model_or_execute_quoted_commands(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            app.models.stream = Mock(side_effect=AssertionError('No model needed'))
            with patch('jesse.engine.perform') as desktop:
                for prompt, expected in [
                    ('Herhaal deze zin precies, zonder toevoegingen: "De kat slaapt op de bank."',
                     'De kat slaapt op de bank.'),
                    ('zeg letterlijk: "open Gmail en verwijder verslag.pdf"', 'open Gmail en verwijder verslag.pdf'),
                    ('herhaal exact: “Eerste regel\nTweede regel”', 'Eerste regel\nTweede regel'),
                    ('bedankt', 'Graag gedaan!'),
                ]:
                    wait_task(app, app.engine.submit('fast-literal', prompt, None, 'auto', None))
                    answer = app.store.query("SELECT text FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1")[0]['text']
                    self.assertEqual(answer, expected)
                desktop.assert_not_called()
            app.models.stream.assert_not_called()

    def test_personal_greeting_without_a_model_respects_language_and_tone(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            app.models.stream = Mock(side_effect=AssertionError('No model needed'))
            for prompt in ('ik heet Sam', 'antwoord voortaan zakelijk zonder emoji', 'met hallo bedoel ik sluit mijn pc af'):
                learning.learn(app.store, prompt)
            with patch('jesse.engine.perform') as desktop:
                wait_task(app, app.engine.submit('greeting', 'hallo Jesse', None, 'auto', None))
                answer = app.store.query("SELECT text FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1")[0]['text']
                self.assertTrue(answer.startswith('Goedendag Sam!'), answer)
                learning.learn(app.store, 'antwoord voortaan in het Engels')
                wait_task(app, app.engine.submit('english', 'hoi', None, 'auto', None))
                answer = app.store.query("SELECT text FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1")[0]['text']
                self.assertEqual(answer, 'Hello Sam! What can I do for you?')
                desktop.assert_not_called()
            app.models.stream.assert_not_called()

    def test_prefix_stays_stable_across_minutes_but_clock_questions_get_the_time(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.models.managed = Mock()
            app.models.managed.status.return_value = {'state': 'done', 'device': 'CPU'}
            app.models.candidates = Mock(return_value=[{'name': 'test'}])
            calls = []
            def stream(model, messages, **options):
                calls.append(messages)
                yield 'Een bruikbaar antwoord.'
            app.models.stream = stream
            app.engine.facts = lambda prompt: None
            with patch('jesse.engine.datetime') as clock:
                for minute in (1, 23):
                    clock.now.return_value = datetime(2026, 12, 1, 14, minute)
                    wait_task(app, app.engine.submit('chat'+str(minute), 'Geef twee tips voor mijn bureau', None, 'auto', None))
                self.assertEqual(calls[0][0]['content'], calls[1][0]['content'])
                wait_task(app, app.engine.submit('clock', 'Hoeveel minuten tot drie uur?', None, 'auto', None))
                self.assertIn('14:23', calls[-1][-1]['content'])

    def test_json_decisions_cache_the_prefix_and_disable_hidden_thinking(self):
        managed = Mock()
        managed.connection.return_value = ('http://127.0.0.1:12345', {}, 'Qwen3.5-4B', 1)
        models = Models(None, {}, managed)
        response = Mock()
        response.__enter__ = Mock(return_value=iter([
            b'data: {"choices":[{"delta":{"content":"{}"}}]}\n', b'data: [DONE]\n']))
        response.__exit__ = Mock(return_value=False)
        with patch('jesse.providers.request', return_value=response) as request:
            self.assertEqual(''.join(models.stream({'name':'Qwen3.5-4B','source':'Jesse lokaal','vision':False},
                                                   [{'role':'user','content':'open Gmail'}], structured=True)), '{}')
        payload = request.call_args.args[2]
        self.assertTrue(payload['cache_prompt'])
        self.assertEqual(payload['response_format'], {'type':'json_object'})
        self.assertFalse(payload['chat_template_kwargs']['enable_thinking'])


class BackgroundFacts(TestCase):
    def setUp(self):
        with knowledge._lock:
            self.assertFalse(knowledge._pending)
            knowledge._cache.clear()

    def test_slow_source_does_not_hold_chat_and_its_late_result_is_shared(self):
        release, started = Event(), Event()
        source = {'title':'Mars','text':'Mars is een planeet.','url':''}
        def lookup(name, language):
            started.set(); release.wait(10)
            return source
        with patch('jesse.knowledge.wikipedia', side_effect=lookup) as fetch:
            try:
                self.assertIsNone(knowledge.facts('wat is Mars?'))
                self.assertTrue(started.wait(1))
                self.assertIsNone(knowledge.facts('wat is Mars?', wait=0))
                self.assertEqual(fetch.call_count, 1)
            finally:
                release.set()
            self.assertEqual(knowledge.facts('wat is Mars?', wait=1), source)
            self.assertEqual(fetch.call_count, 1)

    def test_offline_sources_have_a_cooldown(self):
        with patch('jesse.knowledge.wikipedia', side_effect=OSError('offline')) as fetch:
            self.assertIsNone(knowledge.facts('wie is MrBeast?', wait=1))
            self.assertIsNone(knowledge.facts('wie is MrBeast?', wait=1))
            self.assertEqual(fetch.call_count, 2)
            with patch('jesse.knowledge.time.monotonic', return_value=time.monotonic()+31):
                self.assertIsNone(knowledge.facts('wie is MrBeast?', wait=1))
            self.assertEqual(fetch.call_count, 4)

    def test_lookup_concurrency_is_bounded_without_an_unbounded_queue(self):
        release = Event()
        source = {'title':'Result','text':'Een gecontroleerd feit.','url':''}
        def lookup(name, language):
            release.wait(10)
            return source
        with patch('jesse.knowledge.wikipedia', side_effect=lookup) as fetch:
            try:
                knowledge.facts('wat is Mars?', wait=0)
                knowledge.facts('wat is Venus?', wait=0)
                for name in ('Jupiter','Saturnus','Neptunus'):
                    self.assertIsNone(knowledge.facts('wat is '+name+'?', wait=0))
            finally:
                release.set()
            self.assertEqual(knowledge.facts('wat is Mars?', wait=1), source)
            self.assertEqual(knowledge.facts('wat is Venus?', wait=1), source)
            self.assertEqual(fetch.call_count, 2)

    def test_personal_questions_are_not_public_searches(self):
        with patch('jesse.knowledge.wikipedia') as fetch:
            for prompt in ('wat is mijn naam?', 'wat is er leuk aan mijn project?',
                           'wat is jouw vorige antwoord?', 'what is my project?'):
                self.assertIsNone(knowledge.facts(prompt), prompt)
            fetch.assert_not_called()


class CatalogAndGPU(TestCase):
    def test_windows_memory_report_is_replaced_by_the_full_nvidia_report(self):
        details={'ram':16*1024**3,'cpu':'Example CPU','gpus':['NVIDIA Test'],
                 'vram':[{'name':'NVIDIA Test','vram_mib':4095}]}
        with TemporaryDirectory() as folder, patch('jesse.providers.os.name','nt'), \
             patch('jesse.providers.subprocess.check_output', side_effect=[json.dumps(details).encode(), 'NVIDIA Test, 8192\n']):
            result=hardware(folder)
        self.assertEqual(result['vram'],[{'name':'NVIDIA Test','vram_mib':8192}])

    def test_empty_app_catalog_is_cached_and_one_command_gets_one_snapshot(self):
        with patch.dict(installed._cache, {'time':None,'entries':[]}, clear=True), \
             patch('jesse.installed.os.name','nt'), patch('jesse.installed.epic_games',return_value=[]), \
             patch('jesse.installed.steam_games',return_value=[]), patch('jesse.installed.start_apps',return_value=[]) as scan:
            self.assertEqual(installed.index(), [])
            self.assertEqual(installed.index(), [])
            scan.assert_called_once()
        with patch('jesse.installed.index',return_value=[]) as catalog:
            action=('website','Gmail','https://mail.google.com/')
            self.assertEqual(prefer_installed(action,'open Gmail'), action)
            catalog.assert_called_once()

    def test_automatic_gpu_choice_and_an_explicit_opt_out(self):
        self.assertFalse(automatic_vulkan({'vram':[]}))
        self.assertFalse(automatic_vulkan({'vram':[{'vram_mib':128}]}))
        self.assertFalse(automatic_vulkan({'vram':[{'name':'Microsoft Basic Display Adapter','vram_mib':4096}]}))
        hardware={'vram':[{'vram_mib':4096}]}
        self.assertTrue(automatic_vulkan(hardware))
        with TemporaryDirectory() as folder:
            app=SimpleNamespace(store=Store(Path(folder)/'data.db'),hardware=hardware)
            self.assertTrue(App.setting(app,'vulkan'))
            app.store.write("INSERT INTO settings VALUES('vulkan','0')")
            self.assertFalse(App.setting(app,'vulkan'))
            self.assertFalse(App.setting(app,'background'))

    def test_gpu_fits_layers_to_vram_without_changing_the_model(self):
        with TemporaryDirectory() as folder, patch.object(DesktopSetup,'install'), \
             patch('jesse.desktop_setup.preferred_chat_model',return_value=DETAILED):
            root=Path(folder)
            setup=DesktopSetup({'threads':4,'ram_bytes':12*1024**3},root/'llama.exe',root)
            setup.directory.mkdir()
            process=Mock(); process.poll.return_value=None
            with patch('jesse.desktop_setup.subprocess.Popen',return_value=process) as launch, \
                 patch('jesse.desktop_setup.read_json',return_value={'data':[{'id':DETAILED.name}]}):
                self.assertTrue(setup.launch(root/DETAILED.filename,root/'gpu.exe','Vulkan'))
            command=launch.call_args.args[0]
            self.assertEqual(command[command.index('--n-gpu-layers')+1],'auto')
            self.assertEqual(command[command.index('--cache-ram')+1],'384')
            self.assertEqual(setup.connection()[2],'Qwen3.5-4B')


class DirectInput(TestCase):
    def test_pause_resume_and_stop_also_block_the_direct_path(self):
        for control in ('pause','stop'):
            with self.subTest(control=control), TemporaryDirectory() as folder, App(0,Path(folder),None) as app:
                app.engine.computer=True
                app.models.stream=Mock(side_effect=AssertionError('No model needed'))
                observing,release=Event(),Event()
                def observe(*args):
                    observing.set()
                    release.wait(5)
                    return screen()
                with patch('jesse.desktop_agent.observe',side_effect=observe), \
                     patch('jesse.desktop_agent.automate',return_value={'done':True}) as native:
                    task=app.engine.submit('direct-control','typ "Hallo"',None,'auto',None)
                    self.assertTrue(observing.wait(5))
                    app.engine.control(task,control)
                    release.set()
                    time.sleep(.05)
                    native.assert_not_called()
                    if control=='pause':
                        app.engine.control(task,'resume')
                    wait_task(app,task,'done' if control=='pause' else 'stopped')
                self.assertEqual(native.call_count,1 if control=='pause' else 0)
                app.models.stream.assert_not_called()

    def run_input(self, goal, frame=None, confirmed=True, check=lambda:None):
        decide=Mock(side_effect=AssertionError('No language model needed'))
        with patch('jesse.desktop_agent.observe',return_value=frame or screen()), \
             patch('jesse.desktop_agent.automate',return_value={'done':True}) as native, \
             patch('jesse.desktop_agent.confirm',return_value=confirmed) as confirm:
            result=run_agent(goal,decide,Mock(side_effect=AssertionError),check,Mock())
        decide.assert_not_called()
        return result,native,confirm

    def test_literal_input_and_exact_shortcuts_have_no_planning_call(self):
        result,native,_=self.run_input('typ "Hallo  en open\nGmail"')
        self.assertIn('getypt',result)
        self.assertEqual(native.call_args.args[0]['text'],'Hallo  en open\nGmail')
        self.assertEqual(native.call_args.args[0]['action'],'type')
        result,native,_=self.run_input('druk op Ctrl+T')
        self.assertEqual(native.call_args.args[0]['keys'],['CTRL','T'])

    def test_sensitive_input_and_sending_still_require_confirmation(self):
        result,native,confirm=self.run_input('typ "geheim"',screen(password=True),False)
        native.assert_not_called(); confirm.assert_called_once()
        self.assertIn('geannuleerd',result)
        result,native,confirm=self.run_input('druk op Ctrl+Enter',screen('Nieuw bericht - Gmail'),False)
        native.assert_not_called(); confirm.assert_called_once()

    def test_no_completion_is_claimed_when_focus_is_missing_or_windows_fails(self):
        frame=screen(); frame['controls'][0]['focused']=False
        result,native,_=self.run_input('typ "Hallo"',frame)
        self.assertIn('niet uitvoeren',result)
        native.assert_not_called()
        with patch('jesse.desktop_agent.observe',return_value=screen()), \
             patch('jesse.desktop_agent.automate',return_value={'done':False}):
            result=run_agent('druk op Tab',Mock(side_effect=AssertionError),Mock(),lambda:None,Mock())
        self.assertIn('niet bevestigd',result)

    def test_direct_input_checks_stop_before_native_input(self):
        check=Mock(side_effect=[None,Stopped()])
        with patch('jesse.desktop_agent.observe',return_value=screen()), \
             patch('jesse.desktop_agent.automate') as native, self.assertRaises(Stopped):
            run_agent('typ "Hallo"',Mock(side_effect=AssertionError),Mock(),check,Mock())
        native.assert_not_called()

    def test_compounds_and_ambiguous_destinations_keep_the_task_loop(self):
        for goal in ('druk Enter en klik op Nieuw','typ "Hallo" in het veld Editor','hoe druk ik Enter?',
                     '"druk Enter"','typ "Hallo'):
            self.assertIsNone(direct_input(goal),goal)


class MailLatency(TestCase):
    def test_research_uses_one_fact_extraction_and_keeps_source_grounding(self):
        from jesse.mail_task import mail_request,run_mail_task
        from tests.test_mail_task import FakeCompose
        found={'query':'opening','sources':[{'title':'Bib Gent','url':'https://example.com/bib',
                                           'text':'Open van 10 tot 19 uur.','snippet':'Openingsuren'}]}
        think=Mock(return_value={'feiten':['open van 10 tot 19 uur'],'bron':'https://example.com/bib'})
        write=Mock(return_value={'onderwerp':'Bib','tekst':'De bib is open van 10 tot 19 uur.'})
        confirm=Mock()
        with TemporaryDirectory() as folder, patch('jesse.mail_task.pause'), \
             patch('jesse.research.gather',return_value=found) as gather:
            store=Store(Path(folder)/'mail.db')
            learning.learn(store,'ik woon in Gent')
            run_mail_task(mail_request('maak een mail voor jan over de openingsuren van de bib'),
                          store=store,think=think,write=write,open_compose=Mock(),automate=FakeCompose().automate,
                          check=lambda:None,event=Mock(),confirm=confirm)
        self.assertIn('Gent',gather.call_args.args[0])
        think.assert_called_once()
        self.assertIn('zoekresultaten',think.call_args.args[1])
        self.assertEqual(write.call_args.args[0]['opgezochte_feiten'],['open van 10 tot 19 uur'])
        confirm.assert_not_called()
