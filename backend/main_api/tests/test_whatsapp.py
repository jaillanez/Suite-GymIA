import unittest
from datetime import date, datetime, timedelta

from whatsapp import (
    build_template_message,
    is_send_time,
    mask_token,
    missing_for_enable,
    parse_send_response,
    reminder_params,
    should_retry,
    validate_whatsapp_settings,
)


class SettingsTests(unittest.TestCase):
    def test_valid(self):
        values, errors = validate_whatsapp_settings({
            'enabled': 'true', 'phone_number_id': ' 1234 5678 9012 ', 'template_name': 'vencimiento_abono',
            'template_language': 'es_AR', 'days_before': '3', 'send_hour': 10})
        self.assertEqual(errors, {})
        self.assertEqual(values, {'enabled': True, 'phone_number_id': '123456789012', 'template_name': 'vencimiento_abono',
                                  'template_language': 'es_AR', 'days_before': 3, 'send_hour': 10})

    def test_invalid(self):
        _values, errors = validate_whatsapp_settings({
            'phone_number_id': '12ab', 'template_name': 'Vence Abono', 'template_language': 'español',
            'days_before': 0, 'send_hour': 24})
        self.assertEqual(set(errors), {'phone_number_id', 'template_name', 'template_language', 'days_before', 'send_hour'})

    def test_only_present_fields_and_defaults(self):
        self.assertEqual(validate_whatsapp_settings({}), ({}, {}))
        self.assertEqual(validate_whatsapp_settings({'template_language': ''})[0], {'template_language': 'es_AR'})
        self.assertEqual(validate_whatsapp_settings({'phone_number_id': ''})[0], {'phone_number_id': None})

    def test_missing_for_enable(self):
        self.assertEqual(missing_for_enable(None, False, ''), ['el Phone Number ID', 'el token de acceso', 'el nombre de la plantilla'])
        self.assertEqual(missing_for_enable('123', True, 'x'), [])

    def test_mask(self):
        self.assertIsNone(mask_token(''))
        self.assertEqual(mask_token('EAAG1234567890abcd'), '…abcd')
        self.assertEqual(mask_token('short'), '…')


class MessageTests(unittest.TestCase):
    def test_params_are_cleaned(self):
        self.assertEqual(reminder_params(' Ana\nMaría ', None, 'Pilates   Virginia', date(2027, 1, 9)),
                         ['Ana María', 'tu abono', 'Pilates Virginia', '09/01/2027'])

    def test_payload(self):
        payload = build_template_message('5492645551234', 'vencimiento_abono', 'es_AR', ['Ana', '8 clases', 'Gym', '09/01/2027'])
        self.assertEqual(payload['to'], '5492645551234')
        self.assertEqual(payload['template']['language'], {'code': 'es_AR'})
        self.assertEqual([p['text'] for p in payload['template']['components'][0]['parameters']], ['Ana', '8 clases', 'Gym', '09/01/2027'])

    def test_parse_response(self):
        self.assertEqual(parse_send_response(200, {'messages': [{'id': 'wamid.X'}]}), (True, 'wamid.X', None))
        ok, _id, error = parse_send_response(400, {'error': {'message': 'Template not found', 'code': 132001,
                                                             'error_data': {'details': 'template name does not exist'}}})
        self.assertFalse(ok)
        self.assertEqual(error, 'template name does not exist (código 132001)')
        self.assertEqual(parse_send_response(502, None)[2], 'Respuesta inesperada de Meta (HTTP 502)')
        self.assertFalse(parse_send_response(200, {})[0])


class TimingTests(unittest.TestCase):
    now = datetime(2026, 12, 15, 10, 30)

    def test_send_time(self):
        self.assertTrue(is_send_time(self.now, 10))
        self.assertFalse(is_send_time(self.now, 11))
        self.assertTrue(is_send_time(self.now, None))

    def test_retry(self):
        self.assertTrue(should_retry('failed', 1, self.now - timedelta(hours=2), self.now))
        self.assertFalse(should_retry('failed', 1, self.now - timedelta(minutes=10), self.now))
        self.assertFalse(should_retry('failed', 3, None, self.now))
        self.assertFalse(should_retry('sent', 1, None, self.now))


if __name__ == '__main__':
    unittest.main()
