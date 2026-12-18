import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import intake  # noqa: E402

NOW = datetime(2026, 12, 18, 10, 0)  # viernes


def answers(**kw):
    base = {'goal': 'bienestar', 'conditions': [], 'experience': 'poco', 'age_range': '30a45',
            'preferred_times': [], 'notes': ''}
    base.update(kw)
    return base


class ValidateTests(unittest.TestCase):
    def test_required_and_unknown_values(self):
        clean, errors = intake.validate_intake({'goal': 'volar', 'conditions': ['espalda', 'xx']})
        self.assertEqual(set(errors), {'goal', 'experience', 'age_range'})
        self.assertEqual(clean['conditions'], ['espalda'])

    def test_none_is_dropped_when_something_else_is_chosen(self):
        clean, errors = intake.validate_intake({'goal': 'fuerza', 'experience': 'nunca', 'age_range': 'mas60',
                                                'conditions': ['ninguna', 'espalda'], 'preferred_times': 'noche',
                                                'notes': '  me  duele  '})
        self.assertEqual(errors, {})
        self.assertEqual(clean['conditions'], ['espalda'])
        self.assertEqual(clean['preferred_times'], ['noche'])
        self.assertEqual(clean['notes'], 'me duele')

    def test_notes_too_long(self):
        _, errors = intake.validate_intake({'goal': 'fuerza', 'experience': 'nunca', 'age_range': 'mas60',
                                            'notes': 'x' * (intake.NOTES_MAX + 1)})
        self.assertIn('notes', errors)


class RankTests(unittest.TestCase):
    TEACHERS = [
        {'name': 'Lucas', 'specialties': ['Deportistas', 'Avanzado']},
        {'name': 'Alicia', 'specialties': ['espalda y postura', 'Rehabilitacion', 'Principiantes']},
        {'name': 'Sin match', 'specialties': ['Yoga']},
    ]

    def test_back_pain_beginner_goes_to_alicia_ignoring_case_and_accents(self):
        ranked = intake.rank_instructors(answers(conditions=['espalda', 'articulaciones'], experience='nunca'),
                                         self.TEACHERS)
        self.assertEqual([t['name'] for t in ranked], ['Alicia'])
        self.assertEqual(ranked[0]['score'], 3 + 3 + 2)

    def test_athlete_goes_to_lucas(self):
        ranked = intake.rank_instructors(answers(goal='deporte', experience='seguido'), self.TEACHERS)
        self.assertEqual(ranked[0]['name'], 'Lucas')
        self.assertEqual(ranked[0]['matched'], ['Deportistas', 'Avanzado'])

    def test_pregnancy_weighs_most(self):
        wanted = intake.wanted_specialties(answers(conditions=['embarazo'], experience='nunca'))
        self.assertEqual(max(wanted, key=wanted.get), 'Embarazadas')


class RecommendClassesTests(unittest.TestCase):
    def s(self, sid, starts_at, instructor='Alicia', free=3, booked=False):
        return {'session_id': sid, 'starts_at': starts_at, 'instructor': instructor, 'free': free, 'booked': booked}

    def test_best_instructor_preferred_time_distinct_days(self):
        ranked = [{'name': 'Alicia', 'score': 5}, {'name': 'Lucas', 'score': 1}]
        sessions = [
            self.s(1, datetime(2026, 12, 18, 11, 0)),           # muy pronto (menos de 2 h)
            self.s(2, datetime(2026, 12, 21, 18, 0), 'Lucas'),  # otro profe
            self.s(3, datetime(2026, 12, 21, 19, 0)),
            self.s(4, datetime(2026, 12, 21, 20, 0)),           # mismo día que 3
            self.s(5, datetime(2026, 12, 22, 9, 0)),            # mañana: no es su horario
            self.s(6, datetime(2026, 12, 23, 19, 0), free=0),   # llena
            self.s(7, datetime(2026, 12, 24, 19, 0), booked=True),
            self.s(8, datetime(2026, 12, 28, 19, 0)),
            self.s(9, datetime(2026, 12, 29, 19, 0)),
        ]
        chosen, time_ok = intake.recommend_classes(answers(preferred_times=['noche']), ranked, sessions, NOW)
        self.assertEqual([c['session_id'] for c in chosen], [3, 8, 9])
        self.assertTrue(time_ok)

    def test_best_instructor_at_another_time_beats_other_instructor_at_her_time(self):
        ranked = [{'name': 'Alicia', 'score': 5}]
        sessions = [self.s(1, datetime(2026, 12, 21, 19, 0), 'Lucas'), self.s(2, datetime(2026, 12, 22, 15, 0))]
        chosen, time_ok = intake.recommend_classes(answers(preferred_times=['noche']), ranked, sessions, NOW)
        self.assertEqual(([c['session_id'] for c in chosen], time_ok), ([2], False))

    def test_falls_back_to_any_time_and_any_instructor(self):
        sessions = [self.s(1, datetime(2026, 12, 21, 9, 0), 'Lucas'), self.s(2, NOW + timedelta(days=20))]
        chosen, time_ok = intake.recommend_classes(answers(preferred_times=['noche']), [], sessions, NOW)
        self.assertEqual(([c['session_id'] for c in chosen], time_ok), ([1], False))


class AdviceTests(unittest.TestCase):
    def test_beginner_and_careful(self):
        tips = intake.advice(answers(experience='nunca', conditions=['embarazo']))
        self.assertIn('2 clases por semana', tips[0])
        self.assertIn('médico', tips[1])
        self.assertTrue(intake.summary(answers(conditions=['embarazo']))['careful'])

    def test_minor_discomfort(self):
        tips = intake.advice(answers(experience='seguido', conditions=['espalda']))
        self.assertIn('Contale a tu profe', tips[1])
        self.assertEqual(len(intake.advice(answers(conditions=['ninguna']))), 1)


if __name__ == '__main__':
    unittest.main()
