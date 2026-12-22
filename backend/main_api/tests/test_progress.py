import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import progress  # noqa: E402


class ValidateTests(unittest.TestCase):
    def test_answers_and_note(self):
        values, errors = progress.validate_check({'back': '2', 'energy': 4, 'flexibility': '', 'note': '  me duele  menos '}, False)
        self.assertEqual(errors, {})
        self.assertEqual(values, {'back': 2, 'energy': 4, 'flexibility': None, 'note': 'me duele menos'})

    def test_needs_photo_or_an_answer(self):
        _, errors = progress.validate_check({}, False)
        self.assertIn('photo', errors)
        values, errors = progress.validate_check({}, True)
        self.assertEqual(errors, {})

    def test_out_of_range(self):
        _, errors = progress.validate_check({'back': '7', 'energy': 'mucho', 'note': 'x' * 301}, True)
        self.assertEqual(set(errors), {'back', 'energy', 'note'})


class ScheduleTests(unittest.TestCase):
    def test_first_at_three_months_then_every_five(self):
        self.assertIsNone(progress.next_due([]))
        self.assertEqual(progress.next_due([date(2026, 1, 10)]), date(2026, 4, 10))
        self.assertEqual(progress.next_due([date(2026, 1, 10), date(2026, 4, 12)]), date(2026, 9, 9))
        self.assertFalse(progress.is_due([date(2026, 1, 10)], date(2026, 4, 9)))
        self.assertTrue(progress.is_due([date(2026, 1, 10)], date(2026, 4, 10)))
        self.assertFalse(progress.is_due([], date(2026, 4, 10)))

    def test_months_between(self):
        self.assertEqual(progress.months_between(date(2026, 1, 10), date(2026, 4, 10)), 3)
        self.assertEqual(progress.months_between(date(2026, 1, 10), date(2026, 4, 9)), 2)


class ComparisonTests(unittest.TestCase):
    def test_comparison(self):
        rows = progress.comparison({'back': 2, 'energy': 3, 'flexibility': None}, {'back': 4, 'energy': 3, 'flexibility': 5})
        self.assertEqual([(r['short'], r['before'], r['after'], r['change']) for r in rows],
                         [('Espalda', 2, 4, 'mejor'), ('Energía', 3, 3, 'igual')])
        first = {'back': 3}
        self.assertEqual(progress.comparison(first, first), [])


class MilestoneTests(unittest.TestCase):
    def test_milestones(self):
        self.assertEqual(progress.next_milestone(0), 10)
        self.assertEqual(progress.next_milestone(25), 50)
        self.assertIsNone(progress.next_milestone(500))
        self.assertEqual(progress.reached_milestone(9, 10), 10)
        self.assertIsNone(progress.reached_milestone(10, 11))
        self.assertEqual(progress.reached_milestone(8, 27), 25)

    def test_fresh_milestone_skips_old_ones(self):
        self.assertEqual(progress.fresh_milestone(25), 25)
        self.assertEqual(progress.fresh_milestone(27), 25)
        self.assertIsNone(progress.fresh_milestone(37))
        self.assertIsNone(progress.fresh_milestone(5))

    def test_messages_have_no_health_data(self):
        self.assertEqual(progress.milestone_message(25, 'LG Estudio Pilates'),
                         {'title': '🎉 ¡25 clases!', 'body': 'Llegaste a 25 clases en LG Estudio Pilates. ¡Gracias por ser parte!'})
        message = progress.reminder_message(1, 3)
        self.assertEqual(message['body'], 'Pasaron 3 meses desde tu foto del antes: mirá cuánto avanzaste.')
        self.assertEqual(progress.reminder_message(3, 5)['body'], 'Pasaron 5 meses desde tu último control: mirá cuánto avanzaste.')


if __name__ == '__main__':
    unittest.main()
