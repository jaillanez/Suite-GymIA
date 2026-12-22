"""Tests de member_profile (sin base de datos)."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from member_profile import (  # noqa: E402
    age_on,
    medical_certificate_status,
    plan_status_for,
    validate_member_update,
    validate_new_password,
    validate_self_details,
)

TODAY = date(2026, 12, 8)


class ValidateMemberUpdateTests(unittest.TestCase):
    def test_normalizes_present_fields_only(self):
        changes, errors = validate_member_update({
            'name': '  Lucía ', 'email': 'LUCIA@Mail.com', 'dni': '30.123.456',
            'phone': '', 'birth_date': '12/04/1990', 'plan_end_date': '2027-01-10',
        }, today=TODAY)
        self.assertEqual(errors, {})
        self.assertEqual(changes, {
            'name': 'Lucía', 'email': 'lucia@mail.com', 'dni': '30123456', 'phone': None,
            'birth_date': date(1990, 4, 12), 'plan_end_date': date(2027, 1, 10),
        })

    def test_clearing_optional_fields(self):
        changes, errors = validate_member_update({'email': '', 'dni': None, 'medical_certificate_until': ''}, today=TODAY)
        self.assertEqual(errors, {})
        self.assertEqual(changes, {'email': None, 'dni': None, 'medical_certificate_until': None})

    def test_errors_by_field(self):
        changes, errors = validate_member_update({
            'name': ' ', 'email': 'no-mail', 'dni': '12', 'birth_date': '2030-01-01',
            'plan_end_date': 'mañana', 'role': 'admin', 'notes': 'x' * 2001,
        }, today=TODAY)
        self.assertEqual(set(errors), {'name', 'email', 'dni', 'birth_date', 'plan_end_date', 'role', 'notes'})
        self.assertNotIn('birth_date', changes)
        self.assertNotIn('role', changes)


class DerivedStateTests(unittest.TestCase):
    def test_plan_status(self):
        self.assertEqual(plan_status_for(date(2026, 12, 1), 'active', TODAY), 'inactive')
        self.assertEqual(plan_status_for(date(2026, 12, 8), 'inactive', TODAY), 'active')
        self.assertEqual(plan_status_for(None, 'inactive', TODAY), 'active')
        self.assertEqual(plan_status_for(date(2020, 1, 1), 'frozen', TODAY), 'frozen')

    def test_medical_certificate_status(self):
        self.assertEqual(medical_certificate_status(None, TODAY), 'missing')
        self.assertEqual(medical_certificate_status(date(2026, 12, 7), TODAY), 'expired')
        self.assertEqual(medical_certificate_status(date(2027, 1, 7), TODAY), 'expiring')
        self.assertEqual(medical_certificate_status(date(2027, 1, 8), TODAY), 'valid')

    def test_age(self):
        self.assertEqual(age_on(date(1990, 12, 8), TODAY), 36)
        self.assertEqual(age_on(date(1990, 12, 9), TODAY), 35)
        self.assertIsNone(age_on(None, TODAY))

    def test_password(self):
        self.assertIsNotNone(validate_new_password('corta'))
        self.assertIsNotNone(validate_new_password(None))
        self.assertIsNone(validate_new_password('suficiente'))


class SelfDetailsTests(unittest.TestCase):
    def test_valid_birthday_and_phone(self):
        changes, errors = validate_self_details({'birth_date': '1990-03-15', 'phone': ' 264  471-4106 '}, TODAY)
        self.assertEqual(errors, {})
        self.assertEqual(changes, {'birth_date': date(1990, 3, 15), 'phone': '264 471-4106'})
        changes, _ = validate_self_details({'birth_date': '15/03/1990', 'phone': '+54 9 264 4714106'}, TODAY)
        self.assertEqual(changes['birth_date'], date(1990, 3, 15))

    def test_empty_values_clear(self):
        changes, errors = validate_self_details({'birth_date': '', 'phone': ''}, TODAY)
        self.assertEqual((changes, errors), ({'birth_date': None, 'phone': None}, {}))

    def test_rejects_bad_values(self):
        _, errors = validate_self_details({'birth_date': '2027-01-01', 'phone': '123'}, TODAY)
        self.assertEqual(set(errors), {'birth_date', 'phone'})
        _, errors = validate_self_details({'birth_date': '2025-05-01'}, TODAY)  # 1 año: se equivocó de año
        self.assertIn('birth_date', errors)
        _, errors = validate_self_details({'birth_date': 'ayer', 'phone': '264 abc 4106'}, TODAY)
        self.assertEqual(set(errors), {'birth_date', 'phone'})

    def test_ignores_other_fields(self):
        changes, errors = validate_self_details({'plan': 'libre', 'name': 'X'}, TODAY)
        self.assertEqual((changes, errors), ({}, {}))


if __name__ == '__main__':
    unittest.main()
