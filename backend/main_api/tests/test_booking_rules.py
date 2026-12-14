import os
import sys
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from booking_rules import booking_error, can_cancel_without_penalty, to_local_naive  # noqa: E402


def check(class_date, **overrides):
    values = dict(plan_status='active', plan_end=date(2027, 1, 9), credits=8,
                  credits_from=date(2026, 12, 10), credits_until=date(2027, 1, 9), unlimited=False)
    values.update(overrides)
    return booking_error(class_date, **values)


class BookingErrorTests(unittest.TestCase):
    def test_class_date_must_be_inside_period(self):
        self.assertIsNone(check(date(2026, 12, 10)))
        self.assertIsNone(check(date(2027, 1, 9)))
        self.assertIn('vence el 09/01/2027', check(date(2027, 1, 10)))
        self.assertIn('empieza el 10/12/2026', check(date(2026, 12, 9)))

    def test_no_credits(self):
        self.assertIn('No tenés clases', check(date(2026, 12, 20), credits=0))

    def test_plan_end_applies_when_credits_have_no_expiry(self):
        self.assertIsNotNone(check(date(2027, 1, 10), credits_until=None))

    def test_recovery_credits_outlive_the_plan(self):
        self.assertIsNone(check(date(2027, 1, 15), plan_status='inactive', credits=1, credits_until=date(2027, 1, 20)))

    def test_unlimited_needs_no_credits_but_frozen_blocks(self):
        self.assertIsNone(check(date(2026, 12, 20), credits=0, unlimited=True))
        self.assertIn('congelado', check(date(2026, 12, 20), plan_status='frozen', unlimited=True))


class TimeTests(unittest.TestCase):
    def test_cancel_limit_is_exact(self):
        starts = datetime(2026, 12, 15, 18, 0)
        self.assertTrue(can_cancel_without_penalty(starts, datetime(2026, 12, 15, 15, 0), 3))
        self.assertFalse(can_cancel_without_penalty(starts, datetime(2026, 12, 15, 15, 1), 3))

    def test_to_local_naive(self):
        self.assertEqual(to_local_naive(datetime(2026, 12, 15, 21, tzinfo=timezone.utc)), datetime(2026, 12, 15, 18))
        self.assertEqual(to_local_naive(datetime(2026, 12, 15, 18)), datetime(2026, 12, 15, 18))


if __name__ == '__main__':
    unittest.main()
