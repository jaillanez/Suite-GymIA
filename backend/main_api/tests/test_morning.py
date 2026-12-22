import os
import sys
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import morning  # noqa: E402

TODAY = date(2026, 12, 18)


def s(time, booked, capacity=8, waitlist=0, started=False):
    return {'time': time, 'booked': booked, 'capacity': capacity, 'waitlist': waitlist, 'started': started}


class SummaryTests(unittest.TestCase):
    def test_full_day(self):
        data = {
            'user_name': 'Virginia Tello',
            'sessions': [s('08:00', 1), s('09:00', 8, waitlist=2), s('18:00', 6), s('19:00', 0, started=True)],
            'health': [{'name': 'Ana', 'time': '18:00', 'conditions': ['Dolor de espalda o cuello'], 'careful': False}],
            'first_timers': [{'name': 'Laura', 'time': '09:00'}],
            'birthdays': ['Sol'],
            'expiring': [{'name': 'Mía', 'days_left': 1}, {'name': 'Ema', 'days_left': 3}],
            'unmarked_yesterday': 2,
            'holidays': [{'date': date(2026, 12, 25), 'name': 'Navidad', 'suspended': 20}],
        }
        result = morning.build_summary(data, TODAY)
        self.assertEqual(result['title'], '☀️ Buen día, Virginia')
        self.assertEqual(result['headline'],
                         'Hoy hay 4 clases con 15 reservas (47% de los lugares). La primera es a las 08:00.')
        texts = [i['text'] for i in result['items']]
        self.assertIn('1 clase llena: 09:00. 2 personas esperan un lugar.', texts)
        self.assertTrue(any(t.startswith('Clases con pocos anotados: 08:00 (1 de 8).') for t in texts))  # la de las 19 ya empezó
        self.assertTrue(any('Ana a las 18:00 (dolor de espalda o cuello)' in t for t in texts))
        self.assertTrue(any(t.startswith('Primera clase: Laura (09:00)') for t in texts))
        self.assertIn('Hoy cumple Sol. ¡Saludala!', texts)
        self.assertIn('2 abonos vencen en los próximos 3 días: Mía y Ema.', texts)
        self.assertIn('Ayer quedaron 2 clases sin marcar quién vino.', texts)
        self.assertIn('El viernes 25/12 no hay clases (Navidad): 20 clases suspendidas.', texts)
        self.assertTrue(result['worth_sending'])

    def test_push_has_no_names_or_health(self):
        result = morning.build_summary({
            'sessions': [s('08:00', 3)],
            'health': [{'name': 'Ana', 'time': '08:00', 'conditions': ['Estoy embarazada'], 'careful': True}],
            'first_timers': [{'name': 'Laura', 'time': '08:00'}, {'name': 'Sol', 'time': '08:00'}],
            'birthdays': ['Mía'],
        }, TODAY)
        self.assertEqual(result['push'],
                         '1 clase · 3 reservas. 2 primeras clases, 1 alumna para tener en cuenta y 1 cumple.')
        for word in ('Ana', 'Laura', 'embarazada', 'Mía'):
            self.assertNotIn(word, result['push'])

    def test_quiet_day_is_not_sent(self):
        result = morning.build_summary({}, TODAY)
        self.assertEqual(result['headline'], 'Hoy no hay clases.')
        self.assertEqual(result['items'], [])
        self.assertFalse(result['worth_sending'])
        self.assertEqual(result['title'], '☀️ Buen día')

    def test_initials_do_not_double_the_period(self):
        result = morning.build_summary({'birthdays': ['Ana P.'], 'expiring': [{'name': 'Sol M.', 'days_left': 1}]}, TODAY)
        self.assertEqual([i['text'] for i in result['items']],
                         ['Hoy cumple Ana P. ¡Saludala!', '1 abono vence en los próximos 3 días: Sol M.'])

    def test_drifting_line_and_push(self):
        result = morning.build_summary({'sessions': [s('08:00', 3)], 'drifting': {'pending': 3, 'back': 1}}, TODAY)
        self.assertEqual(result['items'][-1]['text'], '3 alumnas se están alejando. Un mensaje a tiempo ayuda a que vuelvan. '
                                                      'Este mes volvió 1 después de tu mensaje.')
        self.assertEqual(result['items'][-1]['page'], 'admin-drift')
        self.assertEqual(result['push'], '1 clase · 3 reservas. 3 alumnas para recuperar.')
        one = morning.build_summary({'drifting': {'pending': 1, 'back': 0}}, TODAY)
        self.assertEqual(one['items'][0]['text'], '1 alumna se está alejando. Un mensaje a tiempo ayuda a que vuelva.')

    def test_monday_birthday_week(self):
        result = morning.build_summary({'birthdays': ['Ana P.'], 'birthday_week': 'Esta semana cumplen Ana P. (hoy) y Sol M. (viernes 25/12). Un saludo a tiempo hace sentir parte.',
                                        'birthday_week_count': 2}, TODAY)
        self.assertEqual(len(result['items']), 1)  # no repite «Hoy cumple»
        self.assertEqual(result['items'][0]['page'], 'admin-birthdays')
        self.assertEqual(result['push'], 'Hoy no hay clases. 2 cumples esta semana.')
        self.assertNotIn('Ana', result['push'])

    def test_milestones(self):
        result = morning.build_summary({'milestones': [{'name': 'Ana P.', 'count': 50}]}, TODAY)
        self.assertEqual(result['items'][0]['text'], 'Ayer Ana P. llegó a 50 clases. ¡Felicitala!')

    def test_many_names_are_cut(self):
        self.assertEqual(morning._names(['A', 'B', 'C', 'D', 'E', 'F']), 'A, B, C, D y 2 más')
        self.assertEqual(morning._names(['A', 'B']), 'A y B')

    def test_tomorrow_holiday_and_window(self):
        result = morning.build_summary({'holidays': [{'date': date(2026, 12, 19), 'name': 'Cierre', 'suspended': 0}]}, TODAY)
        self.assertEqual(result['items'][0]['text'], 'Mañana no hay clases (Cierre).')
        self.assertTrue(morning.in_send_window(datetime(2026, 12, 18, 7, 30)))
        self.assertFalse(morning.in_send_window(datetime(2026, 12, 18, 7, 29)))
        self.assertFalse(morning.in_send_window(datetime(2026, 12, 18, 10, 0)))


if __name__ == '__main__':
    unittest.main()
