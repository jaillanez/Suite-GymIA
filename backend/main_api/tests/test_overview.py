import unittest
from datetime import date

from overview import absence_percent, member_status, occupancy_by_day, occupancy_by_group, percent

TODAY = date(2026, 12, 17)  # jueves


class OccupancyTests(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(percent(3, 8), 38)
        self.assertEqual(percent(9, 8), 100)
        self.assertIsNone(percent(0, 0))

    def test_by_day_fills_empty_days_and_labels(self):
        sessions = [
            {'day': date(2026, 12, 17), 'capacity': 8, 'booked': 4},
            {'day': date(2026, 12, 17), 'capacity': 8, 'booked': 8},
            {'day': date(2026, 12, 18), 'capacity': 8, 'booked': 10},  # sobrecupo no pasa del 100 %
            {'day': date(2026, 12, 30), 'capacity': 8, 'booked': 1},  # fuera de la semana
        ]
        days = occupancy_by_day(sessions, TODAY)
        self.assertEqual(len(days), 7)
        self.assertEqual([d['label'] for d in days], ['Hoy', 'Vie', 'Sáb', 'Dom', 'Lun', 'Mar', 'Mié'])
        self.assertEqual((days[0]['booked'], days[0]['capacity'], days[0]['percent']), (12, 16, 75))
        self.assertEqual(days[1]['percent'], 100)
        self.assertIsNone(days[2]['percent'])

    def test_by_group_sorted_by_occupancy(self):
        sessions = [
            {'branch': 'Capital', 'capacity': 8, 'booked': 2},
            {'branch': 'Rivadavia', 'capacity': 8, 'booked': 6},
            {'branch': None, 'capacity': 4, 'booked': 1},
        ]
        rows = occupancy_by_group(sessions, 'branch')
        self.assertEqual([r['name'] for r in rows], ['Rivadavia', 'Capital', 'Sin sucursal'])
        self.assertEqual(rows[0]['percent'], 75)


class AbsenceTests(unittest.TestCase):
    def test_absence_percent(self):
        self.assertIsNone(absence_percent([]))
        self.assertEqual(absence_percent([True, True, False, True]), 25)
        self.assertEqual(absence_percent([False]), 100)


class MemberStatusTests(unittest.TestCase):
    def status(self, **member):
        base = {'plan_status': 'active', 'plan_end_date': date(2027, 1, 30), 'class_credits': 4, 'unlimited': False}
        return member_status({**base, **member}, TODAY)

    def test_states(self):
        self.assertEqual(self.status(), 'al_dia')
        self.assertEqual(self.status(plan_status='inactive'), 'sin_abono')
        self.assertEqual(self.status(plan_end_date=date(2026, 12, 16)), 'sin_abono')
        self.assertEqual(self.status(plan_end_date=None), 'sin_abono')
        self.assertEqual(self.status(plan_end_date=date(2026, 12, 24)), 'por_renovar')
        self.assertEqual(self.status(class_credits=0), 'sin_clases')
        self.assertEqual(self.status(class_credits=0, unlimited=True), 'al_dia')


if __name__ == '__main__':
    unittest.main()
