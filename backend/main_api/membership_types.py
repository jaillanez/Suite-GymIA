"""Tipos de abono configurables por gimnasio: validación y cálculo del período.

Sin Flask ni base de datos. Permisos, unicidad del nombre por gimnasio y persistencia
quedan en los endpoints de app.py.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from member_import import parse_date

DURATION_UNITS = ('day', 'week', 'month')
# Tope de duración por unidad (≈ 3 años).
MAX_DURATION = {'day': 1095, 'week': 156, 'month': 36}
MAX_NAME_LENGTH = 60
MAX_DESCRIPTION_LENGTH = 500
MAX_PRICE = Decimal('100000000')
MAX_CLASS_CREDITS = 999

_FIELDS = ('name', 'description', 'price', 'duration_unit', 'duration_count', 'class_credits', 'is_active')


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool):
        raise ValueError
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text.lstrip('-').isdigit():
        raise ValueError
    return int(text)


_THOUSANDS_RE = re.compile(r'^\d{1,3}(\.\d{3})+$')


def parse_money(raw: Any) -> Decimal:
    """Monto escrito a la argentina: "15.000", "15.000,50", "15000,5" o "15000.50". Lanza InvalidOperation."""
    if isinstance(raw, bool):
        raise InvalidOperation
    if isinstance(raw, (int, float, Decimal)):
        value = Decimal(str(raw))
    else:
        text = str(raw).strip().replace('$', '').replace(' ', '')
        if ',' in text:
            text = text.replace('.', '').replace(',', '.')  # el punto es de miles, la coma decimal
        elif _THOUSANDS_RE.match(text):
            text = text.replace('.', '')
        value = Decimal(text)
    if not value.is_finite():
        raise InvalidOperation
    return value


def validate_membership_type(data: dict[str, Any], partial: bool = False) -> tuple[dict[str, Any], dict[str, str]]:
    """Devuelve (valores normalizados, errores por campo).

    Con partial=False (alta) exige nombre, precio, unidad y cantidad. Con partial=True (edición)
    solo valida los campos presentes. class_credits vacío/None significa clases libres.
    """
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}

    for key in data:
        if key not in _FIELDS:
            errors[key] = 'Campo no editable.'

    def present(key: str) -> bool:
        return key in data

    if present('name') or not partial:
        name = ' '.join(str(data.get('name') or '').split())
        if not name:
            errors['name'] = 'El nombre es obligatorio.'
        elif len(name) > MAX_NAME_LENGTH:
            errors['name'] = f'Nombre: máximo {MAX_NAME_LENGTH} caracteres.'
        else:
            values['name'] = name

    if present('description'):
        description = str(data.get('description') or '').strip()
        if len(description) > MAX_DESCRIPTION_LENGTH:
            errors['description'] = f'Descripción: máximo {MAX_DESCRIPTION_LENGTH} caracteres.'
        else:
            values['description'] = description or None

    if present('price') or not partial:
        raw = data.get('price')
        try:
            if raw is None or isinstance(raw, bool) or str(raw).strip() == '':
                raise InvalidOperation
            price = parse_money(raw)
        except InvalidOperation:
            errors['price'] = 'Precio inválido.'
        else:
            if price < 0 or price > MAX_PRICE:
                errors['price'] = 'El precio debe estar entre 0 y 100.000.000.'
            elif price != price.quantize(Decimal('0.01')):
                errors['price'] = 'El precio admite hasta 2 decimales.'
            else:
                values['price'] = price.quantize(Decimal('0.01'))

    if present('duration_unit') or not partial:
        unit = str(data.get('duration_unit') or '').strip().lower()
        if unit not in DURATION_UNITS:
            errors['duration_unit'] = 'Elegí días, semanas o meses.'
        else:
            values['duration_unit'] = unit

    if present('duration_count') or not partial:
        try:
            count = _parse_int(data.get('duration_count'))
        except ValueError:
            errors['duration_count'] = 'La duración debe ser un número entero.'
        else:
            unit = values.get('duration_unit')
            limit = MAX_DURATION.get(unit, max(MAX_DURATION.values()))
            if count < 1 or count > limit:
                errors['duration_count'] = f'La duración debe estar entre 1 y {limit}.'
            else:
                values['duration_count'] = count

    if present('class_credits'):
        raw = data.get('class_credits')
        if raw is None or str(raw).strip() == '':
            values['class_credits'] = None
        else:
            try:
                credits = _parse_int(raw)
            except ValueError:
                errors['class_credits'] = 'La cantidad de clases debe ser un número entero.'
            else:
                if credits < 1 or credits > MAX_CLASS_CREDITS:
                    errors['class_credits'] = f'Las clases deben estar entre 1 y {MAX_CLASS_CREDITS}, o vacío para libre.'
                else:
                    values['class_credits'] = credits
    elif not partial:
        values['class_credits'] = None

    if present('is_active'):
        if not isinstance(data['is_active'], bool):
            errors['is_active'] = 'Valor inválido.'
        else:
            values['is_active'] = data['is_active']

    return values, errors


def validate_duration_limit(unit: str, count: int) -> str | None:
    """Revalida la duración combinada (en edición parcial puede cambiar solo uno de los dos)."""
    limit = MAX_DURATION.get(unit)
    if limit is None:
        return 'Elegí días, semanas o meses.'
    if count < 1 or count > limit:
        return f'La duración debe estar entre 1 y {limit}.'
    return None


def _add_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def period_end(start: date, unit: str, count: int) -> date:
    """Último día incluido en el abono.

    El período es inclusivo: un pase diario vence el mismo día y un mes desde el 10/01 cubre
    hasta el 09/02. Para meses se suma al calendario (31/01 + 1 mes → 28/02 → vence 27/02).
    """
    if unit == 'day':
        return start + timedelta(days=count - 1)
    if unit == 'week':
        return start + timedelta(days=7 * count - 1)
    if unit == 'month':
        return _add_months(start, count) - timedelta(days=1)
    raise ValueError(f'unidad de duración desconocida: {unit}')


def renewal_start(current_end: date | None, today: date) -> date:
    """Inicio sugerido al renovar: el día siguiente al vencimiento si sigue vigente, si no hoy."""
    if current_end and current_end >= today:
        return current_end + timedelta(days=1)
    return today


def parse_start_date(value: Any, today: date) -> tuple[date | None, str | None]:
    """Fecha de inicio de una asignación: vacío = hoy. Devuelve (fecha, error)."""
    if value in (None, ''):
        return today, None
    try:
        parsed = parse_date(value)
    except ValueError:
        return None, 'Fecha de inicio inválida.'
    if parsed is None:
        return today, None
    if abs((parsed - today).days) > 366:
        return None, 'La fecha de inicio debe estar dentro del último o el próximo año.'
    return parsed, None
