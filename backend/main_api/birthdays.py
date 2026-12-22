"""Cumpleaños de las alumnas: quién cumple hoy, esta semana y en las próximas, y el saludo sugerido. Reglas puras.

Las nacidas un 29 de febrero festejan el 28 en los años que no son bisiestos.
La semana va de lunes a domingo. El lunes «Buen día» trae la lista de la semana.
"""
from __future__ import annotations

from datetime import date, timedelta

AHEAD_DAYS = 31
GREETED_EARLY_DAYS = 7  # un saludo anotado hasta una semana antes cuenta para ese cumpleaños
MAX_NAMES = 5

_WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')


def birthday_in(year: int, birth: date) -> date:
    try:
        return birth.replace(year=year)
    except ValueError:  # 29/02 en año no bisiesto
        return date(year, 2, 28)


def next_birthday(birth: date, today: date) -> date:
    this_year = birthday_in(today.year, birth)
    return this_year if this_year >= today else birthday_in(today.year + 1, birth)


def week_bounds(today: date) -> tuple[date, date]:
    monday = today - timedelta(days=today.weekday())
    return monday, monday + timedelta(days=6)


def day_label(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return 'hoy'
    if delta == 1:
        return 'mañana'
    return f'{_WEEKDAYS[day.weekday()]} {day.strftime("%d/%m")}'


def upcoming(members, today: date, days: int = AHEAD_DAYS):
    """members: [{id, birth_date, ...}]. Devuelve las que cumplen entre hoy y `days` días, ordenadas,
    con date, label, turning (años que cumple, si la fecha es creíble), group (hoy | semana | proximas)."""
    _, sunday = week_bounds(today)
    result = []
    for member in members:
        birth = member.get('birth_date')
        if not birth:
            continue
        day = next_birthday(birth, today)
        if (day - today).days > days:
            continue
        turning = day.year - birth.year
        group = 'hoy' if day == today else ('semana' if day <= sunday else 'proximas')
        result.append({**member, 'date': day, 'label': day_label(day, today),
                       'turning': turning if 1 <= turning <= 110 else None, 'group': group})
    result.sort(key=lambda m: (m['date'], str(m.get('name') or '').lower()))
    return result


def greeted(greeting_dates, birthday: date) -> bool:
    """Ya la saludaron para este cumpleaños (desde una semana antes en adelante)."""
    return any(d >= birthday - timedelta(days=GREETED_EARLY_DAYS) for d in greeting_dates)


def greeting(first_name, gym_name) -> str:
    name = ' '.join(str(first_name or '').split()).split(' ')[0]
    gym = ' '.join(str(gym_name or '').split()) or 'el estudio'
    hello = f'¡Feliz cumpleaños, {name}! 🎂' if name else '¡Feliz cumpleaños! 🎂'
    return f'{hello} Todo el equipo de {gym} te desea un día hermoso. ¡Gracias por ser parte! 💛'


def week_line(people, today: date) -> str | None:
    """«Esta semana cumplen Ana P. (miércoles 23/12) y Sol M. (viernes 25/12).» Solo los lunes, desde hoy."""
    if today.weekday() != 0:
        return None
    _, sunday = week_bounds(today)
    week = [p for p in people if today <= p['date'] <= sunday]
    if not week:
        return None
    names = [f'{p["name"]} ({p["label"]})' for p in week]
    shown, rest = names[:MAX_NAMES], len(names) - MAX_NAMES
    if rest > 0:
        text = f'{", ".join(shown)} y {rest} más'
    else:
        text = shown[0] if len(shown) == 1 else f'{", ".join(shown[:-1])} y {shown[-1]}'
    verb = 'cumple' if len(week) == 1 else 'cumplen'
    return f'Esta semana {verb} {text}. Un saludo a tiempo hace sentir parte.'
