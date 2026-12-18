import unittest
from datetime import date, datetime, timedelta

import recovery


NOW = datetime(2026, 12, 17, 14, 0)  # jueves
TODAY = NOW.date()


class OfferWindowTests(unittest.TestCase):
    def test_too_soon_and_too_far(self):
        self.assertFalse(recovery.should_offer_spot(NOW + timedelta(minutes=30), NOW))
        self.assertTrue(recovery.should_offer_spot(NOW + timedelta(hours=1), NOW))
        self.assertTrue(recovery.should_offer_spot(NOW + timedelta(hours=48), NOW))
        self.assertFalse(recovery.should_offer_spot(NOW + timedelta(hours=49), NOW))

    def test_same_slot(self):
        self.assertTrue(recovery.same_slot(datetime(2026, 12, 10, 18), datetime(2026, 12, 17, 18)))
        self.assertFalse(recovery.same_slot(datetime(2026, 12, 10, 19), datetime(2026, 12, 17, 18)))
        self.assertFalse(recovery.same_slot(datetime(2026, 12, 11, 18), datetime(2026, 12, 17, 18)))


class RankingTests(unittest.TestCase):
    def test_usual_first_then_urgency(self):
        ranked = recovery.rank_spot_candidates([
            {'user_id': 1, 'usual': 0, 'classes_left': 5, 'days_left': 2},
            {'user_id': 2, 'usual': 3, 'classes_left': 1, 'days_left': 20},
            {'user_id': 3, 'usual': 0, 'classes_left': 1, 'days_left': 20},
            {'user_id': 4, 'usual': 0, 'classes_left': None, 'days_left': 20},
        ])
        self.assertEqual([c['user_id'] for c in ranked], [2, 1, 3, 4])

    def test_limit(self):
        many = [{'user_id': i, 'usual': 0, 'classes_left': 1, 'days_left': 5} for i in range(20)]
        self.assertEqual(len(recovery.rank_spot_candidates(many)), recovery.OFFER_LIMIT)

    def test_urgency_unlimited_and_zero_days(self):
        self.assertEqual(recovery.urgency(None, 3), 0)
        self.assertEqual(recovery.urgency(2, 0), 2)


class ClassesToUseTests(unittest.TestCase):
    def test_nothing_to_use(self):
        self.assertIsNone(recovery.classes_to_use(0, False, TODAY + timedelta(days=3), TODAY))
        self.assertIsNone(recovery.classes_to_use(3, True, TODAY + timedelta(days=3), TODAY))
        self.assertIsNone(recovery.classes_to_use(3, False, None, TODAY))
        self.assertIsNone(recovery.classes_to_use(3, False, TODAY - timedelta(days=1), TODAY))

    def test_urgent_near_the_end(self):
        soon = recovery.classes_to_use(2, False, TODAY + timedelta(days=5), TODAY)
        self.assertEqual(soon, {'classes': 2, 'until': '2026-12-22', 'days_left': 5, 'urgent': True})
        later = recovery.classes_to_use(2, False, TODAY + timedelta(days=20), TODAY)
        self.assertFalse(later['urgent'])


class MessageTests(unittest.TestCase):
    def test_when_label(self):
        self.assertEqual(recovery.when_label(datetime(2026, 12, 17, 18), TODAY), 'hoy a las 18:00')
        self.assertEqual(recovery.when_label(datetime(2026, 12, 18, 9, 30), TODAY), 'mañana a las 09:30')
        self.assertEqual(recovery.when_label(datetime(2026, 12, 21, 18), TODAY), 'el lunes 21/12 a las 18:00')

    def test_messages(self):
        starts = datetime(2026, 12, 17, 18)
        self.assertIn('Pilates (Capital) hoy a las 18:00', recovery.promoted_message('Pilates', starts, TODAY, 'Capital')['body'])
        self.assertIn('Tocá para reservarlo', recovery.spot_offer_message('Pilates', starts, TODAY)['body'])
        self.assertIn('devolvimos', recovery.suspended_message('Pilates', starts, TODAY, True)['body'])
        self.assertNotIn('devolvimos', recovery.suspended_message('Pilates', starts, TODAY, False)['body'])

    def test_use_classes_message(self):
        one = recovery.use_classes_message(1, TODAY + timedelta(days=1), TODAY)
        self.assertEqual(one['title'], 'Te queda 1 clase por usar')
        self.assertIn('mañana', one['body'])
        many = recovery.use_classes_message(3, date(2026, 12, 24), TODAY)
        self.assertIn('el 24/12', many['body'])

    def test_whatsapp_offer(self):
        text = recovery.whatsapp_offer_text('Ana López', 'Pilates', datetime(2026, 12, 18, 9), TODAY, 'LG')
        self.assertTrue(text.startswith('¡Hola Ana!'))
        self.assertIn('mañana a las 09:00 en LG', text)


class LastPaidClassTests(unittest.TestCase):
    def test_last_credit_spent(self):
        self.assertTrue(recovery.is_last_paid_class('current', 0, False, []))

    def test_credits_remaining_or_free_booking(self):
        self.assertFalse(recovery.is_last_paid_class('current', 2, False, []))
        self.assertFalse(recovery.is_last_paid_class(None, 0, False, []))
        self.assertFalse(recovery.is_last_paid_class('current', 0, True, []))

    def test_renewal_already_loaded(self):
        self.assertFalse(recovery.is_last_paid_class('current', 0, False, [8]))
        self.assertFalse(recovery.is_last_paid_class('current', 0, False, [None]))
        self.assertTrue(recovery.is_last_paid_class('current', 0, False, [0]))


class SuggestNextClassTests(unittest.TestCase):
    NOW = datetime(2026, 12, 17, 10, 0)  # jueves

    def cls(self, sid, starts_at, free=3, booked=False, class_type='Reformer', branch_id=1):
        return {'session_id': sid, 'starts_at': starts_at, 'class_type': class_type, 'branch_id': branch_id,
                'free': free, 'booked': booked}

    def test_next_week_same_slot_after_booking_this_week(self):
        fri = datetime(2026, 12, 18, 16, 0)
        history = [{'starts_at': fri, 'class_type': 'Reformer', 'branch_id': 1}]
        upcoming = [self.cls(1, fri, booked=True), self.cls(2, fri + timedelta(days=7)),
                    self.cls(3, datetime(2026, 12, 19, 9, 0))]
        chosen, times = recovery.suggest_next_class(history, upcoming, self.NOW)
        self.assertEqual((chosen['session_id'], times), (2, 1))

    def test_most_repeated_slot_wins_and_full_classes_are_skipped(self):
        tue, fri = datetime(2026, 12, 8, 18, 0), datetime(2026, 12, 11, 16, 0)
        history = [{'starts_at': tue, 'class_type': 'Reformer', 'branch_id': 1},
                   {'starts_at': tue - timedelta(days=7), 'class_type': 'Reformer', 'branch_id': 1},
                   {'starts_at': fri, 'class_type': 'Reformer', 'branch_id': 1}]
        upcoming = [self.cls(1, datetime(2026, 12, 18, 16, 0)), self.cls(2, datetime(2026, 12, 22, 18, 0), free=0),
                    self.cls(3, datetime(2026, 12, 29, 18, 0))]
        chosen, times = recovery.suggest_next_class(history, upcoming, self.NOW)
        self.assertEqual((chosen['session_id'], times), (3, 2))

    def test_holiday_weeks_are_skipped(self):
        # 25/12 y 1/1 suspendidos (no vienen en upcoming): la sugerencia es el viernes 8/1, dentro del alcance.
        fri = datetime(2026, 12, 18, 16, 0)
        history = [{'starts_at': fri, 'class_type': 'Reformer', 'branch_id': 1}]
        next_open = datetime(2027, 1, 8, 16, 0)
        self.assertLessEqual(next_open, self.NOW + recovery.SUGGEST_AHEAD)
        chosen, _ = recovery.suggest_next_class(history, [self.cls(1, fri, booked=True), self.cls(2, next_open)],
                                                self.NOW)
        self.assertEqual(chosen['session_id'], 2)

    def test_no_history_or_too_soon(self):
        self.assertIsNone(recovery.suggest_next_class([], [self.cls(1, datetime(2026, 12, 18, 16, 0))], self.NOW))
        soon = datetime(2026, 12, 17, 10, 30)
        history = [{'starts_at': soon - timedelta(days=7), 'class_type': 'Reformer', 'branch_id': 1}]
        self.assertIsNone(recovery.suggest_next_class(history, [self.cls(1, soon)], self.NOW))

    def test_reason(self):
        fri = datetime(2026, 12, 18, 16, 0)
        self.assertEqual(recovery.suggestion_reason(fri, 'Reformer', 3), 'Como venís los viernes a las 16:00')
        self.assertEqual(recovery.suggestion_reason(fri, 'Reformer', 1), 'Como reservaste Reformer el viernes a las 16:00')
        self.assertIn('el sábado', recovery.suggestion_reason(datetime(2026, 12, 19, 9), 'Mat', 1))


if __name__ == '__main__':
    unittest.main()
