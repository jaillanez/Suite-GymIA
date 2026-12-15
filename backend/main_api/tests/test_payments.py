import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from membership_types import parse_money, validate_membership_type  # noqa: E402
from payments import cash_summary, contract_balance, validate_payment, validate_void_reason, whatsapp_number  # noqa: E402

TODAY = date(2026, 12, 14)


class ParseMoneyTests(unittest.TestCase):
    def test_argentine_formats(self):
        cases = {'15.000': '15000', '15.000,50': '15000.50', '1.234.567': '1234567', '15000,5': '15000.5',
                 '15000.50': '15000.50', '$ 2.500': '2500', '12.5': '12.5', 15000: '15000'}
        for raw, expected in cases.items():
            self.assertEqual(parse_money(raw), Decimal(expected), raw)

    def test_membership_price_uses_thousands(self):
        values, errors = validate_membership_type({'name': 'Mensual', 'price': '15.000', 'duration_unit': 'month',
                                                   'duration_count': 1})
        self.assertEqual(errors, {})
        self.assertEqual(values['price'], Decimal('15000.00'))


class ValidatePaymentTests(unittest.TestCase):
    def test_valid_payment_defaults_to_today(self):
        values, errors = validate_payment({'method': 'Efectivo', 'amount': '20.000'}, TODAY)
        self.assertEqual(errors, {})
        self.assertEqual(values['kind'], 'payment')
        self.assertEqual(values['method'], 'efectivo')
        self.assertEqual(values['amount'], Decimal('20000.00'))
        self.assertEqual(values['paid_on'], TODAY)

    def test_rejects_bad_values(self):
        _values, errors = validate_payment({'method': 'cheque', 'amount': '0', 'paid_on': '2026-12-15', 'kind': 'x'}, TODAY)
        self.assertEqual(set(errors), {'method', 'amount', 'paid_on', 'kind'})
        for amount in ('-5', 'abc', '', None, True, '1,234'):
            self.assertIn('amount', validate_payment({'method': 'banco', 'amount': amount}, TODAY)[1], amount)

    def test_other_movements_need_description(self):
        self.assertIn('description', validate_payment({'kind': 'expense', 'method': 'efectivo', 'amount': 10}, TODAY)[1])
        values, errors = validate_payment({'kind': 'expense', 'method': 'efectivo', 'amount': 10,
                                           'description': '  artículos  de limpieza ', 'paid_on': '13/12/2026'}, TODAY)
        self.assertEqual(errors, {})
        self.assertEqual(values['description'], 'artículos de limpieza')
        self.assertEqual(values['paid_on'], date(2026, 12, 13))

    def test_void_reason(self):
        self.assertIsNone(validate_void_reason('   '))
        self.assertEqual(validate_void_reason(' cargado  dos veces '), 'cargado dos veces')


class CashSummaryTests(unittest.TestCase):
    def test_totals_skip_voided(self):
        summary = cash_summary([
            {'kind': 'payment', 'method': 'efectivo', 'amount': Decimal('100')},
            {'kind': 'income', 'method': 'efectivo', 'amount': Decimal('20')},
            {'kind': 'expense', 'method': 'efectivo', 'amount': Decimal('30')},
            {'kind': 'payment', 'method': 'banco', 'amount': Decimal('50')},
            {'kind': 'payment', 'method': 'billetera', 'amount': Decimal('999'), 'voided': True},
        ])
        self.assertEqual(summary['cash_expected'], Decimal('90'))
        self.assertEqual(summary['by_method']['banco']['net'], Decimal('50'))
        self.assertEqual(summary['by_method']['billetera']['in'], Decimal('0'))
        self.assertEqual((summary['total_in'], summary['total_out'], summary['total_net']), (Decimal('170'), Decimal('30'), Decimal('140')))
        self.assertEqual(summary['count'], 4)

    def test_balance_never_negative(self):
        self.assertEqual(contract_balance(Decimal('100'), Decimal('40')), Decimal('60'))
        self.assertEqual(contract_balance(Decimal('100'), Decimal('140')), Decimal('0'))
        self.assertEqual(contract_balance(None, None), Decimal('0'))


class WhatsappNumberTests(unittest.TestCase):
    def test_argentine_numbers(self):
        cases = {
            '0264 15 555-1234': '5492645551234',
            '264 555-1234': '5492645551234',
            '+54 9 264 555 1234': '5492645551234',
            '54 264 15 5551234': '5492645551234',
            '11 15 1234-5678': '5491112345678',
            '(011) 1234-5678': '5491112345678',
            '2966 15 123456': '5492966123456',
        }
        for raw, expected in cases.items():
            self.assertEqual(whatsapp_number(raw), expected, raw)

    def test_invalid(self):
        for raw in (None, '', 'sin teléfono', '4221234', '123'):
            self.assertIsNone(whatsapp_number(raw), raw)

    def test_other_country(self):
        self.assertEqual(whatsapp_number('099 123 456', '598'), '59899123456')


if __name__ == '__main__':
    unittest.main()
