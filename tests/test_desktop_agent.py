import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from jesse.computer import automate, core_target
from jesse.desktop_agent import confirmation_reason, editor_save_step, interactive_request, run_agent, validated_action
from jesse.engine import planned_desktop_action
from jesse.tools import Stopped


def screen(title='Naamloos - Kladblok', value='', label='Editor', password=False):
    return {'window': 10, 'pid': 30, 'title': title,
            'windows': [{'id': 10, 'pid': 30, 'title': title, 'active': True}],
            'controls': [{'id': '1,2', 'label': label, 'click': True, 'write': True,
                          'value': value, 'focused': True, 'password': password}]}


class DesktopLoop(TestCase):
    def run_steps(self, steps, snapshots=None, goal='voer de gevraagde computerstappen uit', **options):
        decide = Mock(side_effect=[json.dumps({'plan': ['Voer de gevraagde stappen uit', 'Controleer het resultaat']})] + [json.dumps(step) for step in steps])
        frames = snapshots or [screen()] * len(steps)
        frames = [frames[0], *frames]
        with patch('jesse.desktop_agent.observe', side_effect=frames), \
             patch('jesse.desktop_agent.automate', return_value={'done': True}) as native:
            result = run_agent(goal, decide, Mock(return_value='Geopend'), options.pop('check', lambda: None),
                               options.pop('event', Mock()), **options)
        return result, native, decide

    def test_write_save_observe_then_complete(self):
        steps = [{'action': 'open', 'target': 'kladblok'},
                 {'action': 'write', 'element': '1,2', 'text': 'Brood\nMelk'},
                 {'action': 'keys', 'keys': ['CTRL', 'S']},
                 {'action': 'type', 'text': 'C:\\Users\\Test\\Desktop\\lijst.txt'},
                 {'action': 'keys', 'keys': ['ENTER']},
                 {'action': 'done', 'summary': 'De lijst is opgeslagen.', 'evidence': 'lijst.txt'}]
        frames = [screen(), screen(), screen(value='Brood\nMelk'), screen('Opslaan als'),
                  screen('Opslaan als'), screen('lijst.txt - Kladblok', 'Brood\nMelk')]
        with patch('jesse.desktop_agent.confirm') as confirm:
            result, native, decide = self.run_steps(steps, frames)
        self.assertIn('opgeslagen', result)
        self.assertEqual(native.call_count, 4)
        self.assertEqual(decide.call_count, 7)
        confirm.assert_not_called()
        self.assertTrue(all(call.args[0]['cursor'] for call in native.call_args_list))

    def test_done_needs_real_action_and_visible_evidence(self):
        with self.assertRaisesRegex(RuntimeError, 'niet zichtbaar'):
            self.run_steps([{'action': 'done', 'summary': 'Klaar', 'evidence': 'Kladblok'}] * 3)
        with self.assertRaisesRegex(RuntimeError, 'niet zichtbaar'):
            self.run_steps([{'action': 'type', 'text': 'Hallo'},
                            *([{'action': 'done', 'evidence': 'dit staat nergens'}] * 3)])

    def test_premature_done_in_save_dialog_recovers_and_finishes(self):
        steps = [{'action':'write','element':'1,2','text':'lijst.txt'},
                 {'action':'done','summary':'Klaar','evidence':'Opslaan als'},
                 {'action':'click','element':'1,2'},
                 {'action':'done','summary':'Opgeslagen','evidence':'lijst.txt'}]
        frames = [screen('Opslaan als',label='Bestandsnaam'), screen('Opslaan als',label='Opslaan'),
                  screen('Opslaan als',label='Opslaan'), screen('lijst.txt - Kladblok')]
        result, native, decide = self.run_steps(steps, frames, goal='sla een lijst op')
        self.assertEqual(result, 'Opgeslagen')
        self.assertEqual(native.call_count, 2)
        self.assertTrue(any('opslagvenster' in str(call.args) for call in decide.call_args_list))

    def test_stop_after_deciding_prevents_action(self):
        check = Mock(side_effect=[None, None, Stopped()])
        with patch('jesse.desktop_agent.automate') as native, self.assertRaises(Stopped):
            self.run_steps([{'action': 'click', 'element': '1,2'}], check=check)
        native.assert_not_called()

    def test_invalid_element_does_not_click_and_reports_blocker(self):
        result, native, _ = self.run_steps([{'action': 'click', 'element': '9,9'},
                                            {'action': 'blocked', 'reason': 'De knop staat niet in beeld.'}])
        native.assert_not_called()
        self.assertIn('niet in beeld', result)

    def test_send_confirmation_cancels_all_later_actions(self):
        with patch('jesse.desktop_agent.confirm', return_value=False) as confirm:
            result, native, decide = self.run_steps([{'action': 'click', 'element': '1,2'},
                                                     {'action': 'keys', 'keys': ['ENTER']}],
                                                    [screen(label='Versturen')] * 2)
        native.assert_not_called()
        self.assertEqual(decide.call_count, 2)
        self.assertEqual(confirm.call_count, 1)
        self.assertIn('geannuleerd', result)

    def test_maximum_and_no_progress_are_honest(self):
        with patch('jesse.desktop_agent.time.sleep'), self.assertRaisesRegex(RuntimeError, 'maximum van 3'):
            self.run_steps([{'action': 'wait'}] * 3, limit=3)
        with patch('jesse.desktop_agent.time.sleep'), self.assertRaisesRegex(RuntimeError, 'geen zichtbare voortgang'):
            self.run_steps([{'action': 'wait'}] * 5)

    def test_words_to_type_do_not_authorize_opening_the_named_site(self):
        replies = [json.dumps({'plan':['Typ de woorden']}), json.dumps({'action':'open','target':'youtube'}),
                   json.dumps({'action':'blocked','reason':'De extra openactie is niet gevraagd.'})]
        opener = Mock()
        with patch('jesse.desktop_agent.observe', return_value=screen()):
            result = run_agent('typ de woorden open youtube in het actieve veld', Mock(side_effect=replies),
                               opener, lambda:None, Mock())
        opener.assert_not_called()
        self.assertIn('niet gevraagd', result)

    def test_screenshot_is_passed_to_the_next_decision(self):
        def capture(path):
            path.write_bytes(b'local-screen-image')
        with patch('jesse.desktop_agent.capture_primary_screen', side_effect=capture):
            result, native, decide = self.run_steps([{'action': 'screenshot'},
                                                     {'action': 'blocked', 'reason': 'Onbekend scherm'}])
        self.assertEqual(decide.call_args.args[2], b'local-screen-image')
        native.assert_not_called()

    def test_unexpected_program_switch_stops_before_typing(self):
        first, changed = screen(), dict(screen('Bank'), pid=99)
        with self.assertRaisesRegex(RuntimeError, 'buiten deze taak gewijzigd'):
            self.run_steps([{'action': 'keys', 'keys': ['TAB']}, {'action': 'type', 'text': 'Hallo'}], [first, changed])


class DesktopValidation(TestCase):
    def test_runtime_identity_and_window_must_be_observed(self):
        with self.assertRaises(ValueError):
            validated_action({'action': 'focus', 'window': 999}, screen())
        with self.assertRaises(ValueError):
            validated_action({'action': 'click', 'element': 'wrong'}, screen())
        action = validated_action({'action': 'write', 'element': '1,2', 'text': 'a{b}%+'}, screen())
        self.assertEqual(action['text'], 'a{b}%+')

    def test_sensitive_actions_are_detected_without_model_risk_hint(self):
        for label in ('Versturen', 'Betalen', 'Verwijderen', 'Aanmelden'):
            observed = screen(label=label)
            action = validated_action({'action': 'click', 'element': '1,2'}, observed)
            self.assertTrue(confirmation_reason({}, action, observed))
        observed = screen(password=True)
        self.assertEqual(confirmation_reason({}, {'action': 'type'}, observed), 'een wachtwoord gebruiken')
        self.assertIsNone(confirmation_reason({}, {'action': 'keys', 'keys': ['CTRL', 'T']}, screen()))
        self.assertTrue(confirmation_reason({}, {'action':'keys','keys':['ENTER']}, screen('Discord', label='Message')))
        self.assertIsNone(confirmation_reason({}, {'action':'keys','keys':['ENTER']}, screen('Gmail', label='Berichttekst')))

    def test_literal_typing_does_not_allow_a_send_shortcut_or_other_button(self):
        for proposal in ({'action':'keys','keys':['ENTER']}, {'action':'keys','keys':['CTRL','A']},
                         {'action':'type','text':'Een andere tekst'}):
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                validated_action(proposal, screen(), 'typ "Hallo"')
        frame = screen(label='Versturen')
        frame['controls'][0]['write'] = False
        with self.assertRaises(ValueError):
            validated_action({'action':'click','element':'1,2'}, frame, 'typ "Hallo"')
        self.assertEqual(validated_action({'action':'type','text':'Hallo'}, screen(), 'typ "Hallo"')['text'], 'Hallo')
        self.assertEqual(validated_action({'action':'keys','keys':['CTRL','T']}, screen(), 'druk op Ctrl+T')['keys'], ['CTRL','T'])
        with self.assertRaises(ValueError):
            validated_action({'action':'keys','keys':['CTRL','W']}, screen(), 'druk op Ctrl+T')

    def test_unrequested_app_closing_is_rejected(self):
        with self.assertRaises(ValueError):
            validated_action({'action':'keys','keys':['ALT','F4']}, screen(), 'open kladblok en schrijf een lijst')
        self.assertEqual(validated_action({'action':'keys','keys':['ALT','F4']}, screen(), 'druk op Alt+F4')['keys'], ['ALT','F4'])

    def test_native_input_validation_rejects_bad_keys_scrolls_and_flags(self):
        for action in ({'action': 'keys', 'window': 1, 'keys': ['ENTER', 'CTRL']},
                       {'action': 'keys', 'window': 1, 'keys': ['{evil}']},
                       {'action': 'scroll', 'window': 1, 'amount': 100},
                       {'action': 'scroll', 'window': 1, 'amount': True},
                       {'action': 'type', 'window': 1, 'text': 3},
                       {'action': 'focus', 'window': '1'},
                       {'action': 'click', 'window': 1, 'element': '1', 'label': 'x', 'cursor': 'yes'}):
            with self.subTest(action=action), self.assertRaises(ValueError):
                automate(action)

    def test_native_actions_preserve_payload_and_use_existing_powershell_transport(self):
        response = Mock(stdout=b'{"done":true}')
        for action in ({'action': 'type', 'window': 1, 'text': 'Hello {x}%+'},
                       {'action': 'keys', 'window': 1, 'keys': ['CTRL', 'SHIFT', 'S']},
                       {'action': 'scroll', 'window': 1, 'amount': -3},
                       {'action': 'focus', 'window': 1}):
            with patch('jesse.computer.subprocess.run', return_value=response) as native:
                self.assertEqual(automate(action), {'done': True})
            self.assertEqual(json.loads(native.call_args.kwargs['env']['JESSE_UIA_REQUEST']), action)

    def test_planner_extracts_core_and_never_accepts_invented_targets(self):
        prompt = 'open een video van mrbeast op youtube'
        self.assertEqual(planned_desktop_action(prompt, json.dumps(
            {'action': 'open', 'target': 'mrbeast', 'kind': 'person'}))[2], 'https://www.youtube.com/@MrBeast')
        self.assertIsNone(planned_desktop_action(prompt, '{"action":"open","target":"Netflix","kind":"site"}'))
        self.assertIsNone(planned_desktop_action('open driven', '{"action":"open","target":"drive"}'))
        self.assertEqual(core_target('het nieuwste filmpje van MrBeast'), 'MrBeast')
        self.assertEqual(planned_desktop_action('open kladblok en schrijf een lijst',
                                              '{"action":"open","target":"Notepad","kind":"app"}')[0], 'program')
        self.assertIsNone(planned_desktop_action('open paint', '{"action":"open","target":"Notepad","kind":"app"}'))


class EngineDesktopEntry(TestCase):
    def test_normal_task_entry_observes_and_executes_the_loop(self):
        import time
        from tempfile import TemporaryDirectory
        from jesse.__main__ import App
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.computer = True
            app.models.candidates = lambda mode, vision=False: [{'name': 'mock', 'source': 'Jesse lokaal', 'vision': False}]
            replies = [json.dumps({'plan':['Typ de tekst', 'Controleer het veld']}), json.dumps({'action': 'type', 'text': 'Hallo', 'plan': ['Typ Hallo', 'Controleer het veld']}),
                       json.dumps({'action': 'done', 'summary': 'Hallo staat in het veld.', 'evidence': 'Hallo'})]
            with patch('jesse.engine.Engine.infer', side_effect=replies), \
                 patch('jesse.desktop_agent.observe', side_effect=[screen(), screen(), screen(value='Hallo')]), \
                 patch('jesse.desktop_agent.automate', return_value={'done': True}) as native:
                task = app.engine.submit('desktop-entry', 'typ "Hallo"', None, 'auto', None)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    row = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
                    if row['state'] in ('done','failed','stopped'):
                        break
                    time.sleep(.01)
                self.assertEqual(row['state'], 'done', row)
            self.assertEqual(native.call_count, 1)
            result = app.store.query("SELECT text FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1")[0]['text']
            self.assertEqual(result, 'Hallo staat in het veld.')
            self.assertTrue(any('Plan' in item['value'] for item in app.store.query('SELECT value FROM events WHERE task=?', task)))

    def test_pause_resume_and_stop_block_pending_native_input(self):
        import time
        import threading
        from tempfile import TemporaryDirectory
        from jesse.__main__ import App
        for control in ('pause', 'stop'):
            with self.subTest(control=control), TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
                app.engine.computer = True
                app.models.candidates = lambda mode, vision=False: [{'name': 'mock', 'source': 'Jesse lokaal', 'vision': False}]
                deciding, release = threading.Event(), threading.Event()
                calls = []
                def infer(*args, **kwargs):
                    if not calls:
                        calls.append('plan')
                        return json.dumps({'plan':['Typ de tekst','Controleer het veld']})
                    if len(calls) == 1:
                        calls.append('action')
                        deciding.set()
                        release.wait(5)
                        return json.dumps({'action': 'type', 'text': 'Hallo'})
                    return json.dumps({'action': 'done', 'summary': 'Gereed', 'evidence': 'Hallo'})
                with patch('jesse.engine.Engine.infer', side_effect=infer), \
                     patch('jesse.desktop_agent.observe', return_value=screen(value='Hallo')), \
                     patch('jesse.desktop_agent.automate', return_value={'done': True}) as native:
                    task = app.engine.submit('desktop-control', 'typ "Hallo"', None, 'auto', None)
                    self.assertTrue(deciding.wait(5))
                    app.engine.control(task, control)
                    release.set()
                    time.sleep(.05)
                    native.assert_not_called()
                    if control == 'pause':
                        app.engine.control(task, 'resume')
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        row = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
                        if row['state'] in ('done','failed','stopped'):
                            break
                        time.sleep(.01)
                    self.assertEqual(row['state'], 'done' if control == 'pause' else 'stopped', row)
                    self.assertEqual(native.call_count, 1 if control == 'pause' else 0)


class SaveDestinations(TestCase):
    def test_filename_uses_windows_known_desktop_and_rejects_another_folder(self):
        frame = screen('Opslaan als', '', 'Bestandsnaam')
        frame['folders'] = {'desktop': r'C:\Users\Me\OneDrive\Desktop'}
        action = validated_action({'action': 'write', 'element': '1,2', 'text': 'lijst.txt'}, frame,
                                  'sla de lijst op mijn bureaublad op')
        self.assertEqual(action['text'], r'C:\Users\Me\OneDrive\Desktop\lijst.txt')
        with self.assertRaises(ValueError):
            validated_action({'action': 'write', 'element': '1,2', 'text': r'C:\Other\lijst.txt'}, frame,
                             'sla de lijst op mijn bureaublad op')
        frame['controls'].append({'id':'1,3','label':'Opslaan','click':True,'write':False})
        with self.assertRaisesRegex(ValueError, 'volledige bestandspad'):
            validated_action({'action':'click','element':'1,3'},frame,'sla op mijn bureaublad op')


class EditorSaveSteps(TestCase):
    def test_requested_save_completes_from_observations_without_rewriting_the_document(self):
        goal = 'open kladblok en schrijf een lijst en sla op als lijst.txt op mijn bureaublad'
        frame = screen(value='Brood\nMelk')
        frame['folders'] = {'desktop': r'C:\Users\Me\Desktop'}
        writes = [{'action':{'action':'write','text':'Brood\nMelk'}, 'result':{'done':True,'window_title':'Naamloos - Kladblok'}}]
        step = editor_save_step(goal,frame,writes)
        self.assertEqual(step['keys'], ['CTRL','SHIFT','S'])
        saving = writes + [{'action':step,'result':{'done':True,'editor_save':True}}]
        dialog = screen('Opslaan als',label='Bestandsnaam')
        dialog['folders'] = frame['folders']
        fill = editor_save_step(goal,dialog,saving)
        self.assertEqual(fill['text'], r'C:\Users\Me\Desktop\lijst.txt')
        dialog['controls'][0]['value'] = fill['text']
        dialog['controls'].append({'id':'1,3','label':'Opslaan','click':True,'write':False})
        self.assertEqual(editor_save_step(goal,dialog,saving)['element'], '1,3')
        frame['title'] = 'lijst.txt - Kladblok'
        self.assertEqual(editor_save_step(goal,frame,saving)['action'], 'wait')
        saving.append({'action':{'action':'click'},'result':{'done':True,'editor_save':True,'window_title':'Opslaan als'}})
        self.assertEqual(editor_save_step(goal,frame,saving)['action'], 'done')
        self.assertIsNone(editor_save_step(goal + ' en open YouTube',frame,saving))

    def test_existing_editor_text_is_preserved_in_a_new_document(self):
        frame = screen(value='Mijn bestaande notities', label='Teksteditor')
        frame['folders'] = {'desktop':r'C:\Users\Me\Desktop'}
        history = [{'action':{'action':'open','target':'kladblok'},'result':{'result':'geopend'}}]
        step = editor_save_step('open kladblok en schrijf een lijst en sla op mijn bureaublad op',frame,history)
        self.assertEqual(step['keys'], ['CTRL','N'])
