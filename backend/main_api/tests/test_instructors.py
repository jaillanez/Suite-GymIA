import unittest

import instructors


class InstructorTests(unittest.TestCase):
    def test_name_key_matches_classes(self):
        self.assertEqual(instructors.name_key('  Alicia  Pérez '), instructors.name_key('alicia pérez'))
        self.assertTrue(instructors.is_placeholder('A confirmar'))
        self.assertFalse(instructors.is_placeholder('Lucas'))

    def test_specialties(self):
        self.assertEqual(instructors.clean_specialties(['espalda y postura', ' Espalda  y postura', '', 'Embarazadas']),
                         ['Espalda y postura', 'Embarazadas'])
        self.assertEqual(instructors.clean_specialties('principiantes, avanzado'), ['Principiantes', 'Avanzado'])
        self.assertEqual(len(instructors.clean_specialties([f'x{i}' for i in range(10)])), 6)
        self.assertEqual(instructors.clean_specialties(None), [])

    def test_validation(self):
        clean, errors = instructors.validate_instructor({'name': ' Alicia ', 'bio': 'Profe de reformer', 'specialties': ['rehabilitación']})
        self.assertEqual(errors, {})
        self.assertEqual((clean['name'], clean['specialties']), ('Alicia', ['Rehabilitación']))
        self.assertIn('name', instructors.validate_instructor({'name': ''})[1])
        self.assertIn('name', instructors.validate_instructor({'name': 'A confirmar'})[1])
        self.assertIn('bio', instructors.validate_instructor({'name': 'Lucas', 'bio': 'x' * 300})[1])


if __name__ == '__main__':
    unittest.main()
