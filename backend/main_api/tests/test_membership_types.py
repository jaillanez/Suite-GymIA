import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from membership_types import (  # noqa: E402
    parse_start_date,
    period_end,
    renewal_start,
    validate_duration_limit,
    validate_membership_type,
)


class ValidateMembershipTypeTests(unittest.TestCase):
    def test_full_create_normalizes_values(self):
        values, errors = validate_membership_type({
            'name': '  3 veces   por semana ', 'price': '15000,50', 'duration_unit': 'MONTH',
            'duration_count': '1', 'class_credits': '12', 'description': ' ',
        })
        self.assertEqual(errors, {})
        self.assertEqual(values['name'], '3 veces por semana')
        self.assertEqual(values['price'], Decimal('15000.50'))
        self.assertEqual(values['duration_unit'], 'month')
        self.assertEqual(values['duration_count'], 1)
        self.assertEqual(values['class_credits'], 12)
        self.assertIsNone(values['description'])

    def test_create_requires_core_fields_and_defaults_to_unlimited(self):
        values, errors = validate_membership_type({'name': 'Libre', 'price': 0, 'duration_unit': 'month', 'duration_count': 1})
        self.assertEqual(errors, {})
        self.assertIsNone(values['class_credits'])

        _, errors = validate_membership_type({})
        self.assertEqual(set(errors), {'name', 'price', 'duration_unit', 'duration_count'})

    def test_rejects_bad_values(self):
        _, errors = validate_membership_type({
            'name': 'x' * 61, 'price': '-1', 'duration_unit': 'year', 'duration_count': 'dos',
            'class_credits': 0, 'is_active': 'yes', 'gym_settings_id': 2,
        })
        self.assertEqual(set(errors), {'name', 'price', 'duration_unit', 'duration_count', 'class_credits',
                                       'is_active', 'gym_settings_id'})

    def test_price_precision_and_non_numbers(self):
        for bad in ('12,345', '12.3456', 'abc', 'NaN', 'Infinity', True, ''):
            _, errors = validate_membership_type({'price': bad}, partial=True)
            self.assertIn('price', errors, bad)

    def test_duration_limit_depends_on_unit(self):
        _, errors = validate_membership_type({'name': 'a', 'price': 1, 'duration_unit': 'month', 'duration_count': 37})
        self.assertIn('duration_count', errors)
        _, errors = validate_membership_type({'name': 'a', 'price': 1, 'duration_unit': 'day', 'duration_count': 365})
        self.assertNotIn('duration_count', errors)
        self.assertIsNotNone(validate_duration_limit('month', 40))
        self.assertIsNone(validate_duration_limit('day', 40))

    def test_partial_only_validates_present_fields(self):
        values, errors = validate_membership_type({'class_credits': ''}, partial=True)
        self.assertEqual(errors, {})
        self.assertEqual(values, {'class_credits': None})


class PeriodTests(unittest.TestCase):
    def test_period_end_is_inclusive(self):
        start = date(2026, 1, 10)
        self.assertEqual(period_end(start, 'day', 1), start)
        self.assertEqual(period_end(start, 'week', 1), date(2026, 1, 16))
        self.assertEqual(period_end(start, 'month', 1), date(2026, 2, 9))
        self.assertEqual(period_end(start, 'month', 12), date(2027, 1, 9))

    def test_month_end_clamping(self):
        self.assertEqual(period_end(date(2026, 1, 31), 'month', 1), date(2026, 2, 27))
        self.assertEqual(period_end(date(2026, 11, 30), 'month', 3), date(2027, 2, 27))

    def test_renewal_start(self):
        today = date(2026, 5, 1)
        self.assertEqual(renewal_start(date(2026, 5, 20), today), date(2026, 5, 21))
        self.assertEqual(renewal_start(date(2026, 5, 1), today), date(2026, 5, 2))
        self.assertEqual(renewal_start(date(2026, 4, 30), today), today)
        self.assertEqual(renewal_start(None, today), today)

    def test_parse_start_date(self):
        today = date(2026, 5, 1)
        self.assertEqual(parse_start_date('', today), (today, None))
        self.assertEqual(parse_start_date('2026-05-15', today), (date(2026, 5, 15), None))
        self.assertIsNotNone(parse_start_date('nope', today)[1])
        self.assertIsNotNone(parse_start_date('2030-01-01', today)[1])


if __name__ == '__main__':
    unittest.main()
