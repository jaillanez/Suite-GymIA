import unittest
from datetime import date

import holidays


class EasterTests(unittest.TestCase):
    def test_known_dates(self):
        self.assertEqual(holidays.easter(2026), date(2026, 4, 5))
        self.assertEqual(holidays.easter(2027), date(2027, 3, 28))
        self.assertEqual(holidays.easter(2028), date(2028, 4, 16))


class NationalTests(unittest.TestCase):
    def test_2027_matches_official_calendar(self):
        days = {h['date']: h for h in holidays.national_holidays(2027)}
        for expected in (date(2027, 1, 1), date(2027, 2, 8), date(2027, 2, 9), date(2027, 3, 24), date(2027, 3, 26),
                         date(2027, 4, 2), date(2027, 5, 25), date(2027, 6, 21), date(2027, 7, 9),
                         date(2027, 8, 16), date(2027, 10, 11), date(2027, 12, 8), date(2027, 12, 25)):
            self.assertIn(expected, days)
            self.assertFalse(days[expected]['pending'])
        self.assertTrue(days[date(2027, 11, 20)]['pending'])  # sábado: decide el Gobierno
        self.assertNotIn(date(2027, 3, 25), days)  # Jueves Santo es no laborable, no feriado

    def test_moving_rule(self):
        self.assertEqual(holidays.moved_to_monday(date(2027, 8, 17)), date(2027, 8, 16))   # martes
        self.assertEqual(holidays.moved_to_monday(date(2027, 6, 17)), date(2027, 6, 21))   # jueves
        self.assertEqual(holidays.moved_to_monday(date(2026, 10, 12)), date(2026, 10, 12))  # lunes
        self.assertIsNone(holidays.moved_to_monday(date(2027, 11, 20)))                     # sábado


class RuleTests(unittest.TestCase):
    def test_branch_scope(self):
        self.assertTrue(holidays.holiday_applies(None, 3))
        self.assertTrue(holidays.holiday_applies(3, 3))
        self.assertFalse(holidays.holiday_applies(3, 4))

    def test_validation(self):
        today = date(2026, 12, 17)
        clean, errors = holidays.validate_holiday({'date': '2026-12-24', 'name': '  Nochebuena ', 'branch_id': '2'}, today)
        self.assertEqual(errors, {})
        self.assertEqual((clean['name'], clean['branch_id']), ('Nochebuena', 2))
        self.assertIn('date', holidays.validate_holiday({'date': '2026-12-01'}, today)[1])
        self.assertIn('date', holidays.validate_holiday({'date': 'mañana'}, today)[1])
        self.assertEqual(holidays.validate_holiday({'date': '2026-12-31'}, today)[0]['name'], 'Feriado')


if __name__ == '__main__':
    unittest.main()
