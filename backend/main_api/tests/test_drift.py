import os
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import drift  # noqa: E402

TODAY = date(2026, 12, 20)  # domingo
START = date(2026, 9, 1)


def v(days_ago, attended=None, hour=18):
    day = TODAY - timedelta(days=days_ago)
    return {'at': datetime(day.year, day.month, day.day, hour, 0), 'attended': attended}


def member(**kw):
    base = {'visits': [], 'has_upcoming': False, 'plan_status': 'active', 'plan_end_date': TODAY + timedelta(days=20),
            'renewed': False, 'membership_start': date(2026, 8, 1), 'credits_left': None, 'unlimited': False,
            'last_contact': None}
    base.update(kw)
    return base


def keys(result):
    return [r['key'] for r in result['reasons']]


class AssessTests(unittest.TestCase):
    def test_regular_member_is_fine(self):
        self.assertIsNone(drift.assess(member(visits=[v(3), v(10), v(17)]), TODAY, START))

    def test_upcoming_booking_or_frozen_is_fine(self):
        self.assertIsNone(drift.assess(member(visits=[v(40)], has_upcoming=True), TODAY, START))
        self.assertIsNone(drift.assess(member(visits=[v(40)], plan_status='frozen'), TODAY, START))

    def test_away_for_weeks(self):
        result = drift.assess(member(visits=[v(15), v(22)]), TODAY, START)
        self.assertEqual(keys(result), ['sin_venir'])
        self.assertEqual(result['level'], 'media')
        self.assertEqual(result['reasons'][0]['text'], 'Hace 15 días que no viene.')
        self.assertEqual(drift.assess(member(visits=[v(25), v(32)]), TODAY, START)['level'], 'alta')

    def test_absent_marks_do_not_count_as_visits(self):
        once = drift.assess(member(visits=[v(20), v(9, False), v(2, False)]), TODAY, START)
        self.assertEqual(keys(once), ['una_vez', 'faltas'])
        result = drift.assess(member(visits=[v(27), v(20), v(9, False), v(2, False)]), TODAY, START)
        self.assertEqual(keys(result), ['sin_venir', 'faltas'])
        self.assertEqual(result['days_away'], 20)
        self.assertEqual(result['level'], 'alta')

    def test_came_once_and_never_again(self):
        result = drift.assess(member(visits=[v(9)], membership_start=TODAY - timedelta(days=10)), TODAY, START)
        self.assertEqual(keys(result), ['una_vez'])
        self.assertIn('Vino una sola vez, hace 9 días', result['reasons'][0]['text'])
        # con la historia más vieja que la ventana, no es «una sola vez»
        older = member(visits=[v(9)], total_came=12)
        self.assertIsNone(drift.assess(older, TODAY, START))

    def test_last_visit_older_than_the_window(self):
        result = drift.assess(member(visits=[], last_ever=TODAY - timedelta(days=80), total_came=30), TODAY, START)
        self.assertEqual(keys(result), ['sin_venir'])
        self.assertEqual(result['days_away'], 80)

    def test_imported_members_count_from_when_the_studio_started(self):
        recent_start = TODAY - timedelta(days=5)
        self.assertIsNone(drift.assess(member(), TODAY, recent_start))  # recién empezaron a usar la app
        result = drift.assess(member(), TODAY, TODAY - timedelta(days=30))
        self.assertEqual(keys(result), ['nunca'])
        self.assertIn('desde que el estudio usa la app (hace 30 días)', result['reasons'][0]['text'])
        joined = drift.assess(member(membership_start=TODAY - timedelta(days=16)), TODAY, START)
        self.assertEqual(joined['reasons'][0]['text'], 'Se anotó hace 16 días y todavía no vino a ninguna clase.')

    def test_expired_without_renewal(self):
        result = drift.assess(member(visits=[v(12)], plan_end_date=TODAY - timedelta(days=4), plan_status='inactive',
                                     total_came=9), TODAY, START)
        self.assertEqual(keys(result), ['vencido'])
        self.assertEqual(result['level'], 'alta')
        self.assertIsNone(drift.assess(member(plan_end_date=TODAY - timedelta(days=4), renewed=True), TODAY, START))
        self.assertIsNone(drift.assess(member(plan_end_date=TODAY - timedelta(days=45), plan_status='inactive'), TODAY, START))

    def test_frequency_drop(self):
        visits = [v(d) for d in (30, 33, 36, 40, 44, 50)] + [v(5)]
        result = drift.assess(member(visits=visits), TODAY, START)
        self.assertEqual(keys(result), ['baja'])
        self.assertEqual(result['reasons'][0]['text'], 'Vino 1 vez en las últimas 4 semanas; las 4 anteriores, 6.')

    def test_unused_credits_alone_is_not_enough(self):
        m = member(visits=[v(3), v(10)], credits_left=4, plan_end_date=TODAY + timedelta(days=3))
        self.assertIsNone(drift.assess(m, TODAY, START))
        m['visits'] = [v(16), v(23)]
        self.assertEqual(keys(drift.assess(m, TODAY, START)), ['sin_venir', 'sin_usar'])

    def test_contacted_goes_last(self):
        a = drift.assess(member(visits=[v(30)], last_contact=TODAY - timedelta(days=2), total_came=5), TODAY, START)
        b = drift.assess(member(visits=[v(15), v(22)]), TODAY, START)
        self.assertTrue(a['contacted'])
        self.assertEqual(sorted([a, b], key=drift.sort_key), [b, a])
        old = drift.assess(member(visits=[v(30)], last_contact=TODAY - timedelta(days=12), total_came=5), TODAY, START)
        self.assertFalse(old['contacted'])


class MessageTests(unittest.TestCase):
    def test_usual_slot(self):
        self.assertEqual(drift.usual_slot([v(15), v(22), v(29, hour=9)]), 'sábado 18:00')
        self.assertIsNone(drift.usual_slot([v(15), v(23, hour=9)]))
        self.assertIsNone(drift.usual_slot([v(15, False), v(22, False)]))

    def test_messages(self):
        away = drift.assess(member(visits=[v(15), v(22)]), TODAY, START)
        self.assertEqual(drift.message('Ana María', 'LG Estudio Pilates', away),
                         '¡Hola Ana! ¿Cómo estás? Hace unos días que no te vemos por LG Estudio Pilates y te extrañamos 💛 '
                         '¿Te reservo el sábado 18:00 como siempre?')
        once = drift.assess(member(visits=[v(9)]), TODAY, START)
        self.assertIn('después de tu primera clase en LG', drift.message('Sol', 'LG', once))
        expired = drift.assess(member(visits=[v(12)], plan_end_date=date(2026, 12, 16), plan_status='inactive',
                                      total_came=4), TODAY, START)
        self.assertIn('Tu abono venció el 16/12. Si querés seguir, te lo renovamos.',
                      drift.message('Mía', 'LG', expired, date(2026, 12, 16)))

    def test_message_for_a_drop(self):
        visits = [v(d) for d in (30, 33, 36, 40, 44, 50)] + [v(5)]
        result = drift.assess(member(visits=visits), TODAY, START)
        self.assertTrue(drift.message('Ana', 'LG', result).startswith('¡Hola Ana! ¿Cómo estás? Te extrañamos más seguido en LG'))

    def test_messages_never_mention_absences(self):
        result = drift.assess(member(visits=[v(20), v(9, False), v(2, False)]), TODAY, START)
        text = drift.message('Ana', 'LG', result).lower()
        self.assertNotIn('falt', text)

    def test_came_back(self):
        at = datetime(2026, 12, 10, 12, 0)
        self.assertTrue(drift.came_back(at, [datetime(2026, 12, 11, 9, 0)]))
        self.assertFalse(drift.came_back(at, [datetime(2026, 12, 9, 9, 0)]))


if __name__ == '__main__':
    unittest.main()
