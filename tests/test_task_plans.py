"""Exercise ordered requests through the real engine without controlling the test pc."""
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from jesse.computer import parse_command, perform
from tests.understanding import Exam


class TaskPlans(unittest.TestCase):
    def test_composer_preserves_explicit_fields_and_quoted_conjunctions(self):
        prompt = ('open Gmail en maak een email aan Test@example.com '
                  'met onderwerp "Afspraak" met tekst "Hallo en open morgen de deur"')
        plan = parse_command(prompt)
        self.assertEqual(len(plan[2]), 1)
        action = plan[2][0]
        fields = parse_qs(urlsplit(action[2]).query)
        self.assertEqual(fields['to'], ['Test@example.com'])
        self.assertEqual(fields['su'], ['Afspraak'])
        self.assertEqual(fields['body'], ['Hallo en open morgen de deur'])
        with patch('jesse.computer.open_chrome') as chrome:
            text, artifact = perform(action, Path('unused.png'))
        chrome.assert_called_once_with(action[2])
        self.assertIn('controleren', text)
        self.assertIsNone(artifact)

    def test_addresses_in_message_text_are_not_recipients(self):
        action = parse_command('open Gmail en maak een mail met tekst "Schrijf aan fake@example.com en open Drive"')[2][0]
        fields = parse_qs(urlsplit(action[2]).query)
        self.assertNotIn('to', fields)
        self.assertEqual(fields['body'], ['Schrijf aan fake@example.com en open Drive'])

    def test_unfinished_quotes_do_not_execute_any_prior_step(self):
        exam = Exam()
        try:
            for prompt in ('open Gmail en maak een mail met tekst "Hallo en open YouTube',
                           "open Gmail en maak een mail met tekst 'Hallo en open YouTube"):
                self.assertEqual(exam.ask(prompt), ('ask',))
                self.assertEqual(exam.actions, [('ask',)])
        finally:
            exam.close()

    def test_gmail_followup_uses_only_this_conversations_confirmed_destination(self):
        exam = Exam()
        try:
            exam.ask('open Gmail', 'mail-context')
            self.assertEqual(exam.ask('maak een email', 'mail-context'),
                             ('open', 'https://mail.google.com/mail/u/0/?view=cm&fs=1'))
            self.assertEqual(exam.ask('maak een email', 'unrelated'), 'chat')
        finally:
            exam.close()

    def test_failed_step_stops_later_actions_and_reports_completed_work(self):
        exam = Exam()
        try:
            with patch('jesse.engine.perform', side_effect=[('Gmail is geopend.', None), RuntimeError('Geen toegang')]) as run:
                exam.ask('open Gmail en open Drive en open YouTube')
            self.assertEqual(run.call_count, 2)
            row = exam.app.store.query('SELECT state,detail FROM tasks ORDER BY rowid DESC LIMIT 1')[0]
            self.assertEqual(row['state'], 'failed')
            self.assertIn('Gmail is geopend', row['detail'])
            self.assertIn('Stap 2', row['detail'])
        finally:
            exam.close()

    def test_clarification_stops_remaining_steps(self):
        exam = Exam()
        try:
            exam.ask('open Gmail en open mail en open YouTube')
            self.assertEqual(len(exam.actions), 2)
            self.assertEqual(exam.actions[-1], ('ask',))
        finally:
            exam.close()

    def test_multiple_requested_files_are_kept_separately(self):
        exam = Exam()
        try:
            def create(tool, content, task, folder, *args, **kwargs):
                target = folder / (task + '.html')
                target.write_text(content)
                return target
            with patch('jesse.engine.execute', side_effect=create):
                exam.ask('open Gmail en maak een document met tekst: Hallo en maak een document met tekst: Tot ziens')
            rows = exam.app.store.query("SELECT artifact FROM messages WHERE artifact IS NOT NULL")
            self.assertEqual(len(rows), 2)
            self.assertNotEqual(rows[0]['artifact'], rows[1]['artifact'])
            self.assertEqual([(exam.app.folder / row['artifact']).read_text() for row in rows], ['Hallo', 'Tot ziens'])
        finally:
            exam.close()

    def test_draft_generation_receives_the_conversation_context(self):
        exam = Exam()
        try:
            exam.ask('Hallo', 'mail-history')
            exam.app.store.write("INSERT INTO messages(conversation,role,text) VALUES('mail-history','user','Ik ben morgen om 14 uur beschikbaar.')")
            exam.app.models.candidates = lambda mode: [{'name': 'test'}]
            draft = '{"onderwerp":"Afspraak","tekst":"Morgen ben ik om 14 uur beschikbaar."}'
            with patch('jesse.engine.Engine.infer', return_value=draft) as model:
                got = exam.ask('open Gmail en schrijf een mail over mijn beschikbaarheid', 'mail-history')
            self.assertEqual(got[0], 'open')
            fields = parse_qs(urlsplit(got[1]).query)
            self.assertEqual(fields['body'], ['Morgen ben ik om 14 uur beschikbaar.'])
            messages = model.call_args.args[2]
            self.assertTrue(any('14 uur' in message['content'] for message in messages))
        finally:
            exam.close()
