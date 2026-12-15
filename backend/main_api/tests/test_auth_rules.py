import unittest
from datetime import datetime, timedelta

from auth_rules import (
    login_lock_remaining,
    parse_login_identifier,
    register_failure,
    session_lifetime,
    should_renew,
)


class IdentifierTests(unittest.TestCase):
    def test_email(self):
        self.assertEqual(parse_login_identifier('  Ana@Mail.COM '), ('email', 'ana@mail.com'))

    def test_dni_with_dots_and_spaces(self):
        self.assertEqual(parse_login_identifier('30.123.456'), ('dni', '30123456'))
        self.assertEqual(parse_login_identifier(' 30 123 456 '), ('dni', '30123456'))
        self.assertEqual(parse_login_identifier('ab-12345'), ('dni', 'AB12345'))

    def test_invalid(self):
        for raw in ('', None, '123', 'hola mundo!', '1' * 16):
            self.assertEqual(parse_login_identifier(raw), (None, None), raw)


class SessionTests(unittest.TestCase):
    def test_lifetime_by_role(self):
        self.assertEqual(session_lifetime('cliente', 90, 12), timedelta(days=90))
        self.assertEqual(session_lifetime(None, 90, 12), timedelta(days=90))
        self.assertEqual(session_lifetime('admin', 90, 12), timedelta(hours=12))
        self.assertEqual(session_lifetime('recepcion', 90, 0), timedelta(hours=1))

    def test_renew(self):
        now = datetime(2026, 12, 15, 12)
        self.assertFalse(should_renew(now - timedelta(minutes=30), now, timedelta(days=90)))
        self.assertFalse(should_renew(now - timedelta(days=8), now, timedelta(days=90)))
        self.assertTrue(should_renew(now - timedelta(days=9), now, timedelta(days=90)))
        self.assertTrue(should_renew(now - timedelta(hours=2), now, timedelta(hours=12)))


class ThrottleTests(unittest.TestCase):
    now = datetime(2026, 12, 15, 12)

    def test_counts_inside_window_and_resets_after(self):
        failures, start = register_failure(0, None, self.now)
        self.assertEqual((failures, start), (1, self.now))
        failures, start = register_failure(failures, start, self.now + timedelta(minutes=5))
        self.assertEqual((failures, start), (2, self.now))
        self.assertEqual(register_failure(7, self.now, self.now + timedelta(minutes=16)), (1, self.now + timedelta(minutes=16)))

    def test_lock(self):
        self.assertEqual(login_lock_remaining(7, self.now, self.now, 8), 0)
        self.assertEqual(login_lock_remaining(8, self.now, self.now + timedelta(minutes=5), 8), 600)
        self.assertEqual(login_lock_remaining(8, self.now, self.now + timedelta(minutes=15), 8), 0)
        self.assertEqual(login_lock_remaining(8, None, self.now, 8), 0)


if __name__ == '__main__':
    unittest.main()
