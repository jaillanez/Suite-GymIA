"""Cobros y caja: validación de movimientos, totales del día y número de WhatsApp.

Sin Flask ni base de datos. Permisos, cierre de caja y persistencia quedan en app.py.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from member_import import parse_date
from membership_types import parse_money

METHODS = ('efectivo', 'billetera', 'banco')
# payment: cobro a un alumno · income: otro ingreso · expense: egreso (sale plata de la caja)
KINDS = ('payment', 'income', 'expense')
MAX_AMOUNT = Decimal('100000000')
MAX_DESCRIPTION = 200
MAX_REASON = 200


def validate_payment(data: dict[str, Any], today: date) -> tuple[dict[str, Any], dict[str, str]]:
    """Devuelve (valores normalizados, errores por campo) de un movimiento de caja."""
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}

    kind = str(data.get('kind') or 'payment').strip().lower()
    if kind not in KINDS:
        errors['kind'] = 'Tipo de movimiento inválido.'
    values['kind'] = kind

    method = str(data.get('method') or '').strip().lower()
    if method not in METHODS:
        errors['method'] = 'Elegí efectivo, billetera o banco.'
    values['method'] = method

    try:
        raw = data.get('amount')
        if raw is None or str(raw).strip() == '':
            raise InvalidOperation
        amount = parse_money(raw)
    except (InvalidOperation, ValueError):
        errors['amount'] = 'Monto inválido.'
    else:
        if amount <= 0 or amount > MAX_AMOUNT:
            errors['amount'] = 'El monto debe ser mayor a 0.'
        elif amount != amount.quantize(Decimal('0.01')):
            errors['amount'] = 'El monto admite hasta 2 decimales.'
        else:
            values['amount'] = amount.quantize(Decimal('0.01'))

    description = ' '.join(str(data.get('description') or '').split())
    if len(description) > MAX_DESCRIPTION:
        errors['description'] = f'Máximo {MAX_DESCRIPTION} caracteres.'
    elif kind in ('income', 'expense') and not description:
        errors['description'] = 'Contá de qué es el movimiento.'
    values['description'] = description or None

    try:
        paid_on = parse_date(data.get('paid_on')) or today
    except ValueError:
        errors['paid_on'] = 'Fecha inválida.'
    else:
        if paid_on > today:
            errors['paid_on'] = 'No se pueden cargar cobros con fecha futura.'
        values['paid_on'] = paid_on

    return values, errors


def validate_void_reason(raw: Any) -> str | None:
    reason = ' '.join(str(raw or '').split())
    return reason[:MAX_REASON] if reason else None


def signed_amount(kind: str, amount: Decimal) -> Decimal:
    return -amount if kind == 'expense' else amount


def cash_summary(movements: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Totales por medio de pago. Cada movimiento: kind, method, amount (Decimal) y voided (bool).

    Los anulados no suman. 'cash_expected' es el efectivo que tiene que haber en la caja.
    """
    by_method = {method: {'in': Decimal('0'), 'out': Decimal('0')} for method in METHODS}
    count = 0
    for item in movements:
        if item.get('voided'):
            continue
        count += 1
        bucket = by_method.setdefault(item['method'], {'in': Decimal('0'), 'out': Decimal('0')})
        bucket['out' if item['kind'] == 'expense' else 'in'] += item['amount']
    for bucket in by_method.values():
        bucket['net'] = bucket['in'] - bucket['out']
    return {
        'by_method': by_method,
        'total_in': sum((b['in'] for b in by_method.values()), Decimal('0')),
        'total_out': sum((b['out'] for b in by_method.values()), Decimal('0')),
        'total_net': sum((b['net'] for b in by_method.values()), Decimal('0')),
        'cash_expected': by_method['efectivo']['net'],
        'count': count,
    }


def contract_balance(price: Decimal | None, paid: Decimal | None) -> Decimal:
    """Lo que falta pagar de un abono (nunca negativo)."""
    return max(Decimal(price or 0) - Decimal(paid or 0), Decimal('0'))


def whatsapp_number(phone: str | None, country_code: str = '54') -> str | None:
    """Número para wa.me. Argentina: celular = 54 9 + área + número, sin el 0 ni el 15.

    "0264 15 555-1234" → "5492645551234". None si no parece un celular válido.
    """
    digits = re.sub(r'\D', '', phone or '')
    if not digits:
        return None
    if digits.startswith('00'):
        digits = digits[2:]
    if country_code == '54':
        if digits.startswith('54'):
            digits = digits[2:]
            if digits.startswith('9'):
                digits = digits[1:]
        digits = digits.lstrip('0')
        if len(digits) == 12:
            # Área de 2 a 4 dígitos seguida de 15: se saca el 15.
            for area in (2, 3, 4):
                if digits[area:area + 2] == '15':
                    digits = digits[:area] + digits[area + 2:]
                    break
        if len(digits) != 10:
            return None
        return '549' + digits
    if digits.startswith(country_code):
        return digits if 8 <= len(digits) <= 15 else None
    digits = digits.lstrip('0')
    full = country_code + digits
    return full if 8 <= len(full) <= 15 else None
