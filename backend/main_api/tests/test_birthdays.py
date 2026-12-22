import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import birthdays  # noqa: E402

MONDAY = date(2026, 12, 21)


def m(name, birth):
    return {'id': name, 'name': name, 'birth_date': birth}


class BirthdayTests(unittest.TestCase):
    def test_groups_and_order(self):
        people = birthdays.upcoming([
            m('Sol', date(1990, 12, 25)), m('Ana', date(1985, 12, 21)), m('Mía', date(2000, 1, 10)),
            m('Ema', date(1992, 12, 20)), m('Sin', None), m('Lejos', date(1980, 3, 1)),
        ], MONDAY)
        self.assertEqual([(p['name'], p['group'], p['label']) for p in people], [
            ('Ana', 'hoy', 'hoy'), ('Sol', 'semana', 'viernes 25/12'), ('Mía', 'proximas', 'domingo 10/01'),
        ])
        self.assertEqual(people[0]['turning'], 41)
        self.assertEqual(people[2]['turning'], 27)  # el año que viene

    def test_yesterday_is_next_year(self):
        self.assertEqual(birthdays.next_birthday(date(1992, 12, 20), MONDAY), date(2027, 12, 20))

    def test_leap_day(self):
        self.assertEqual(birthdays.next_birthday(date(2000, 2, 29), date(2027, 2, 1)), date(2027, 2, 28))
        self.assertEqual(birthdays.next_birthday(date(2000, 2, 29), date(2028, 2, 1)), date(2028, 2, 29))

    def test_unbelievable_age_is_hidden(self):
        people = birthdays.upcoming([m('Error', date(2026, 12, 22)), m('Vieja', date(1800, 12, 22))], MONDAY)
        self.assertEqual([p['turning'] for p in people], [None, None])

    def test_greeted(self):
        bday = date(2026, 12, 25)
        self.assertTrue(birthdays.greeted([date(2026, 12, 19)], bday))
        self.assertFalse(birthdays.greeted([date(2026, 12, 10)], bday))
        self.assertFalse(birthdays.greeted([], bday))

    def test_week_line_only_on_mondays(self):
        people = birthdays.upcoming([m('Ana P.', date(1985, 12, 23)), m('Sol M.', date(1990, 12, 25)),
                                     m('Mía', date(2000, 1, 10))], MONDAY)
        self.assertEqual(birthdays.week_line(people, MONDAY),
                         'Esta semana cumplen Ana P. (miércoles 23/12) y Sol M. (viernes 25/12). Un saludo a tiempo hace sentir parte.')
        self.assertIsNone(birthdays.week_line(people, date(2026, 12, 22)))
        self.assertIsNone(birthdays.week_line([], MONDAY))

    def test_greeting(self):
        self.assertEqual(birthdays.greeting('Ana María', 'LG Estudio Pilates'),
                         '¡Feliz cumpleaños, Ana! 🎂 Todo el equipo de LG Estudio Pilates te desea un día hermoso. '
                         '¡Gracias por ser parte! 💛')


if __name__ == '__main__':
    unittest.main()
