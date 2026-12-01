"""Persistent learning is user data, never a new source of desktop authority."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
import time

from jesse import learning
from jesse.__main__ import App
from jesse.engine import clarify_followup
from jesse.store import Store, now
from tests.understanding import Exam


class LearningMemory(TestCase):
    def setUp(self):
        self.folder = self.enterContext(TemporaryDirectory())
        self.path = Path(self.folder) / 'test.db'
        self.store = Store(self.path)

    def test_facts_survive_restart_and_corrections_replace_the_old_value(self):
        for prompt in ('ik heet Marlon', 'nee, mijn naam is Jesse', 'onthou even dat ik in Gent woon'):
            self.assertIsNotNone(learning.learn(self.store, prompt))
        store = Store(self.path)
        self.assertEqual(learning.recall(store, 'hoe heet ik?'), 'Je naam is Jesse.')
        self.assertEqual(learning.recall(store, 'waar woon ik?'), 'Je woonplaats is Gent.')
        self.assertEqual(len([e for e in learning.entries(store) if e['kind'] == 'name']), 1)
        self.assertNotIn('Marlon', learning.context(store, 'schrijf een introductie'))

    def test_meanings_are_editable_and_deletable_without_a_cache(self):
        learning.learn(self.store, 'met huiswerk bedoel ik Google Docs')
        self.assertEqual(learning.expand_request(self.store, 'open huiswerk'), 'open Google Docs')
        row = self.store.query('SELECT id FROM notes')[0]
        self.store.write('UPDATE notes SET text=? WHERE id=?', 'Als ik "huiswerk" zeg, bedoel ik "OneDrive".', row['id'])
        self.assertEqual(learning.expand_request(self.store, 'open huiswerk'), 'open OneDrive')
        self.store.write('DELETE FROM notes WHERE id=?', row['id'])
        self.assertEqual(learning.expand_request(self.store, 'open huiswerk'), 'open huiswerk')

    def test_current_operation_is_preserved_and_no_extra_steps_are_learned(self):
        learning.learn(self.store, 'met werk bedoel ik open Gmail')
        self.assertEqual(learning.expand_request(self.store, 'open werk'), 'open Gmail')
        self.assertEqual(learning.expand_request(self.store, 'zoek werk'), 'zoek werk')
        for meaning in ('sluit mijn pc af', 'verwijder Downloads', 'Gmail en open YouTube', '"Gmail', 'Gmail\nopen Drive'):
            learning.remember(self.store, 'meaning', meaning, 'werk')
            self.assertEqual(learning.expand_request(self.store, 'open werk'), 'open werk', meaning)
            self.assertNotIn(meaning, learning.context(self.store, 'werk'))
        for prompt in ('werk', 'hallo', 'wat is werk', 'ik wil weten wat werk betekent', 'open werk niet'):
            self.assertEqual(learning.expand_request(self.store, prompt), prompt)

    def test_expanding_a_step_preserves_literal_text_in_other_steps(self):
        learning.learn(self.store, 'met huiswerk bedoel ik Google Docs')
        self.assertEqual(learning.expand_request(self.store, 'open huiswerk en typ "Hallo  en open\nDrive"'),
                         'open Google Docs en typ "Hallo  en open\nDrive"')

    def test_quoted_words_are_not_aliases_and_keep_words_that_look_like_filler(self):
        from jesse.computer import parse_command

        learning.learn(self.store, 'met huiswerk bedoel ik Google Docs')
        for prompt in ('zoek "huiswerk"', 'zoek "huiswerk snel"', 'open "huiswerk"'):
            self.assertEqual(learning.expand_request(self.store, prompt), prompt)
        self.assertEqual(parse_command('zoek "huiswerk snel"')[1], 'huiswerk snel')

    def test_quoted_meanings_and_malformed_edited_notes(self):
        learning.learn(self.store, 'als ik “mijn schrijfplek” zeg, bedoel ik “Google Docs”.')
        self.assertIn('Google Docs', learning.recall(self.store, 'wat bedoel ik met mijn schrijfplek?'))
        self.assertIsNone(learning.parse_note(r'Je naam is "fout\q".'))
        self.store.write('INSERT INTO notes(text,updated) VALUES(?,?)', r'Je naam is "fout\q".', now())
        self.assertTrue(learning.entries(self.store))

    def test_simultaneous_retries_produce_one_note(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda _: learning.learn(self.store, 'met huiswerk bedoel ik Google Docs'), range(12)))
        self.assertEqual(len(self.store.query('SELECT id FROM notes')), 1)

    def test_remember_and_forget_are_specific_and_keep_ordinary_notes(self):
        learning.learn(self.store, 'mijn naam is Marlon')
        learning.learn(self.store, 'met huiswerk bedoel ik Google Docs')
        learning.learn(self.store, 'onthoud dat mijn project een moestuin voor kinderen is')
        learning.learn(self.store, 'onthoud dat mijn project een moestuin voor kinderen is')
        self.assertEqual(len(self.store.query('SELECT id FROM notes')), 3)
        self.assertIn('moestuin', learning.recall(self.store, 'wat heb je onthouden?'))
        learning.recall(self.store, 'vergeet mijn naam')
        learning.recall(self.store, 'vergeet wat huiswerk betekent')
        self.assertEqual(len(self.store.query('SELECT id FROM notes')), 1)
        self.assertIn('moestuin', learning.context(self.store, 'schrijf de introductie voor het project'))

    def test_newest_manual_preference_wins_and_forgetting_removes_duplicates(self):
        self.store.write('INSERT INTO notes(text,updated) VALUES(?,?)', 'Je antwoordstijl is "uitgebreid".', now())
        self.store.write('INSERT INTO notes(text,updated) VALUES(?,?)', 'Je antwoordstijl is "kort".', now())
        self.assertNotIn('uitgebreid', learning.context(self.store, 'leg uit'))
        learning.recall(self.store, 'vergeet mijn antwoordstijl')
        self.assertFalse(learning.entries(self.store))

    def test_large_memory_keeps_valid_bounded_context_and_prioritises_profile(self):
        import json

        learning.remember(self.store, 'name', 'Lina')
        learning.remember(self.store, 'style', 'kort zonder emoji')
        for i in range(10):
            learning.learn(self.store, f'onthoud dat gegeven {i} ' + 'x' * 1400)
            learning.remember(self.store, 'meaning', 'y' * 500, f'begrip{i}')
        context = learning.context(self.store, ' '.join(f'begrip{i}' for i in range(10)))
        self.assertLessEqual(len(context), 2200)
        self.assertEqual(json.loads(context)['naam_gebruiker'], 'Lina')
        self.assertEqual(json.loads(context)['antwoordvoorkeur_gebruiker'], 'kort zonder emoji')

    def test_questions_stories_quotes_and_negations_do_not_teach(self):
        for prompt in ('hoe heet ik?', 'ik heet niet Marlon', 'ik heet Marlon?',
                       'mijn broer heet Marlon', 'leg uit wat "onthoud mijn naam" betekent',
                       'hij zegt: met huiswerk bedoel ik Google Docs',
                       '"met huiswerk bedoel ik Google Docs"', 'ik heet Piet en open Gmail'):
            self.assertIsNone(learning.learn(self.store, prompt), prompt)
        self.assertFalse(self.store.query('SELECT id FROM notes'))
        self.assertEqual(learning.learn(self.store, 'onthoud dit niet'), 'Ik sla dit niet op.')
        self.assertFalse(self.store.query('SELECT id FROM notes'))


class LearningInChat(TestCase):
    def test_interactive_task_uses_the_taught_destination_with_the_same_scope(self):
        from unittest.mock import patch

        exam = Exam()
        try:
            exam.ask('met huiswerk bedoel ik Google Docs')
            goals = []

            def agent(goal, decide, open_target, check, event, done=()):
                goals.append((goal, list(done)))
                with self.assertRaises(ValueError):
                    open_target('YouTube')  # still limited to what was asked
                return 'Gereed.'

            with patch('jesse.engine.run_agent', agent), patch('jesse.engine.time.sleep'):
                exam.ask('open huiswerk en klik op Nieuw')
            # Jesse opens the taught destination himself first; the task loop continues from there.
            self.assertEqual(goals, [('open Google Docs en klik op Nieuw', ['Google Docs is geopend in Chrome'])])
            self.assertEqual(exam.actions, [('open', 'https://docs.google.com/document/')])
        finally:
            exam.close()

    def test_meaning_works_across_conversations_and_in_an_ordered_plan(self):
        exam = Exam()
        try:
            self.assertEqual(exam.ask('met huiswerk bedoel ik Google Docs', 'teaching'), 'chat')
            self.assertFalse(exam.actions)
            for prompt in ('open huiswerk', 'kun jij huiswerk voor mij openen?', 'zou je misschien huiswerk willen openen?'):
                self.assertEqual(exam.ask(prompt, 'new-chat'), ('open', 'https://docs.google.com/document/'))
            self.assertEqual(exam.ask('open huiswerk en open Gmail'),
                             ('steps', (('open', 'https://docs.google.com/document/'), ('open', 'https://mail.google.com/'))))
            self.assertEqual(exam.ask('huiswerk'), 'chat')
        finally:
            exam.close()

    def test_correcting_an_open_destination_learns_but_does_not_open_it_yet(self):
        exam = Exam()
        try:
            exam.ask('open drive', 'correction')
            self.assertEqual(exam.ask('nee, ik bedoel OneDrive', 'correction'), 'chat')
            self.assertFalse(exam.actions)
            self.assertEqual(exam.ask('open drive', 'new-chat'), ('open', 'https://onedrive.live.com/'))
            exam.ask('vertel iets over mijn vakantie', 'no-open')
            exam.ask('nee, ik bedoel Gmail', 'no-open')
            self.assertEqual(len(learning.entries(exam.app.store)), 1)
        finally:
            exam.close()

    def test_remember_this_uses_previous_user_message_in_this_conversation(self):
        exam = Exam()
        try:
            exam.ask('mijn project is een moestuin voor kinderen', 'project')
            exam.ask('mijn project is een computerspel', 'other-project')
            exam.ask('onthoud dit', 'project')
            self.assertIn('moestuin', learning.context(exam.app.store, 'schrijf een introductie'))
            self.assertNotIn('computerspel', learning.context(exam.app.store, 'schrijf een introductie'))
        finally:
            exam.close()

    def wait(self, app, task):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = app.store.query('SELECT state,detail FROM tasks WHERE id=?', task)[0]
            if state['state'] in ('done', 'failed', 'stopped'):
                self.assertEqual(state['state'], 'done', state)
                return
            time.sleep(.01)
        self.fail('Chat task did not finish')

    def test_personal_context_and_style_reach_the_model_in_a_new_chat(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.facts = lambda prompt: None
            app.models.managed = Mock()
            app.models.managed.status.return_value = {'state': 'done', 'device': 'CPU'}
            app.models.candidates = Mock(return_value=[{'name': 'test'}])
            app.models.stream = Mock(side_effect=lambda *a, **k: iter(['Een helder antwoord.']))
            for prompt in ('ik heet Marlon', 'antwoord voortaan uitgebreid', 'antwoord voortaan kort zonder emoji',
                           'onthoud dat mijn project een moestuin voor kinderen is'):
                self.wait(app, app.engine.submit('teaching', prompt, None, 'auto', None))
            self.wait(app, app.engine.submit('fresh', 'Schrijf een introductie voor het project', None, 'auto', None))
            messages = app.models.stream.call_args.args[1]
            self.assertIn('kort zonder emoji', messages[0]['content'])
            self.assertNotIn('antwoordstijl is uitgebreid', messages[0]['content'])
            self.assertIn('moestuin voor kinderen', messages[0]['content'])
            self.assertIn('Marlon', messages[0]['content'])
            self.assertEqual(messages[-1]['content'], 'Schrijf een introductie voor het project')

    def test_device_facts_still_answer_immediately_with_personal_memory(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.models.stream = Mock()
            learning.learn(app.store, 'ik heet Sam')
            self.wait(app, app.engine.submit('hardware', 'welke processor heb ik', None, 'auto', None))
            answer = app.store.query("SELECT text FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1")[0]['text']
            self.assertEqual(answer, 'Je processor is ' + str(app.models.system['cpu']) + '.')
            app.models.stream.assert_not_called()

    def test_source_attachment_and_scheduled_run_cannot_teach(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.models.candidates = Mock(return_value=[{'name': 'test'}])
            app.models.stream = Mock(side_effect=lambda *a, **k: iter(['Dit is brontekst.']))
            app.engine.facts = lambda prompt: None
            self.wait(app, app.engine.submit('source', 'Onthoud dat ik in Gent woon', None, 'auto',
                                            {'type': 'text/plain', 'data': b'bron: ik heet Piet'}))
            app.store.submit('scheduled', 'schedule', 'met huiswerk bedoel ik Google Docs', None)
            app.engine.run({'id': 'scheduled', 'conversation': 'schedule', 'prompt': 'met huiswerk bedoel ik Google Docs',
                            'tool': None, 'attachment': None, 'scheduled': True, 'mode': 'auto',
                            'stopped': False, 'paused': False})
            self.assertFalse(app.store.query('SELECT id FROM notes'))

    def test_long_answer_does_not_erase_the_question_or_use_another_chat(self):
        with TemporaryDirectory() as folder, App(0, Path(folder), None) as app:
            app.engine.facts = lambda prompt: None
            app.models.managed = Mock()
            app.models.managed.status.return_value = {'state': 'done', 'device': 'CPU'}
            app.models.candidates = Mock(return_value=[{'name': 'test'}])
            app.models.stream = Mock(return_value=iter(['Kort antwoord.']))
            app.store.submit('first', 'topic', 'Leg fotosynthese uit voor mijn spreekbeurt', None)
            app.store.finish('first', 'topic', 'Planten gebruiken zonlicht. ' * 500, None)
            app.store.submit('other', 'private', 'Bespreek mijn andere project', None)
            app.store.finish('other', 'private', 'Dit is een ander gesprek.', None)
            self.wait(app, app.engine.submit('topic', 'wat?', None, 'auto', None))
            messages = app.models.stream.call_args.args[1]
            self.assertIn('Leg fotosynthese uit voor mijn spreekbeurt', [m['content'] for m in messages])
            self.assertFalse(any('ander gesprek' in m['content'] for m in messages))
            self.assertLessEqual(sum(len(m['content']) for m in messages[1:]), 8500)
            self.assertIsNone(clarify_followup(app.store, 'topic', '?'))
