"""Feriados del estudio: reglas puras.

Los feriados nacionales de Argentina salen de la Ley 27.399: fechas fijas, Carnaval y Viernes Santo según la
Pascua, y cuatro trasladables que pasan a lunes (martes/miércoles al lunes anterior, jueves/viernes al lunes
siguiente). Si un trasladable cae sábado o domingo, el Gobierno decide (Decreto 614/2025): queda «a confirmar»
y no se carga solo. Los días no laborables (Jueves Santo, puentes turísticos) no son feriados: cada estudio
decide y los carga a mano.
"""
from __future__ import annotations

from datetime import date, timedelta

NAME_MAX = 60

_FIXED = (
    (1, 1, 'Año Nuevo'),
    (3, 24, 'Día de la Memoria por la Verdad y la Justicia'),
    (4, 2, 'Día del Veterano y de los Caídos en Malvinas'),
    (5, 1, 'Día del Trabajador'),
    (5, 25, 'Revolución de Mayo'),
    (6, 20, 'Paso a la Inmortalidad de Belgrano'),
    (7, 9, 'Día de la Independencia'),
    (12, 8, 'Inmaculada Concepción de María'),
    (12, 25, 'Navidad'),
)
_MOVABLE = (
    (6, 17, 'Paso a la Inmortalidad de Güemes'),
    (8, 17, 'Paso a la Inmortalidad de San Martín'),
    (10, 12, 'Día del Respeto a la Diversidad Cultural'),
    (11, 20, 'Día de la Soberanía Nacional'),
)


def easter(year: int) -> date:
    """Domingo de Pascua (calendario gregoriano, algoritmo anónimo de Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def moved_to_monday(day: date) -> date | None:
    """Día en que se observa un feriado trasladable, o None si cae en fin de semana (lo decide el Gobierno)."""
    weekday = day.weekday()  # lunes = 0
    if weekday in (1, 2):
        return day - timedelta(days=weekday)
    if weekday in (3, 4):
        return day + timedelta(days=7 - weekday)
    if weekday == 0:
        return day
    return None


def national_holidays(year: int) -> list[dict]:
    """Feriados nacionales del año, ordenados. `pending` = trasladable en fin de semana, falta la decisión oficial."""
    sunday = easter(year)
    items = [{'date': date(year, m, d), 'name': name, 'pending': False} for m, d, name in _FIXED]
    items += [
        {'date': sunday - timedelta(days=48), 'name': 'Carnaval', 'pending': False},
        {'date': sunday - timedelta(days=47), 'name': 'Carnaval', 'pending': False},
        {'date': sunday - timedelta(days=2), 'name': 'Viernes Santo', 'pending': False},
    ]
    for m, d, name in _MOVABLE:
        original = date(year, m, d)
        observed = moved_to_monday(original)
        if observed is None:
            items.append({'date': original, 'name': f'{name} (a confirmar si se pasa a viernes o lunes)',
                          'pending': True})
        else:
            label = name if observed == original else f'{name} (trasladado)'
            items.append({'date': observed, 'name': label, 'pending': False})
    return sorted(items, key=lambda item: item['date'])


def holiday_applies(holiday_branch_id, session_branch_id) -> bool:
    """Un feriado sin sucursal vale para todo el estudio; con sucursal, solo para esa."""
    return holiday_branch_id is None or holiday_branch_id == session_branch_id


def validate_holiday(data, today: date) -> tuple[dict, dict]:
    """(datos limpios, errores) de un feriado cargado a mano: fecha de hoy en adelante y un nombre corto."""
    errors, clean = {}, {}
    try:
        clean['date'] = date.fromisoformat(str(data.get('date') or ''))
        if clean['date'] < today:
            errors['date'] = 'Elegí una fecha de hoy en adelante'
    except ValueError:
        errors['date'] = 'Elegí una fecha'
    name = ' '.join(str(data.get('name') or '').split())
    if len(name) > NAME_MAX:
        errors['name'] = f'El nombre puede tener hasta {NAME_MAX} letras'
    clean['name'] = name or 'Feriado'
    branch = data.get('branch_id')
    if branch in (None, '', 0, '0'):
        clean['branch_id'] = None
    else:
        try:
            clean['branch_id'] = int(branch)
        except (TypeError, ValueError):
            errors['branch_id'] = 'Sucursal inválida'
    return clean, errors
