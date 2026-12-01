"""Jesse's understanding exams run with every test: a change may never make him misread a sentence again."""
from unittest import TestCase

from tests.understanding import run
from tests.understanding_cases import CASES, LEARNING_FINAL
from tests.understanding_final import FINAL
from tests.understanding_holdout import HOLDOUT


class UnderstandingExams(TestCase):
    def check(self, cases):
        failures = run(cases=cases, show=False)
        self.assertEqual(failures, [], "\n".join(f"{p!r}: verwacht {e}, kreeg {g}" for p, e, g in failures))

    def test_main_exam(self):
        self.check(CASES)

    def test_second_exam(self):
        self.check(HOLDOUT)

    def test_third_exam(self):
        self.check(FINAL)

    def test_learning_transfer_exam(self):
        self.check(LEARNING_FINAL)
