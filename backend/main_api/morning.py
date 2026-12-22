"""Resumen de la mañana para el estudio: qué pasa hoy y qué conviene hacer. Reglas puras, sin IA.

app.py junta los datos del día y estas funciones arman los renglones del panel y el texto corto de la notificación.
La notificación se ve en la pantalla bloqueada: lleva solo números, nunca nombres ni datos de salud.
"""
from __future__ import annotations

from datetime import date, time

SEND_FROM = time(7, 30)   # la notificación sale desde esta hora...
SEND_UNTIL = time(10, 0)  # ...y hasta esta (si el proceso estuvo parado un rato, igual llega)
LOW_SHARE = 0.25          # una clase con un cuarto o menos de los lugares ocupados está «floja»
EXPIRING_DAYS = 3
MAX_NAMES = 4

_WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')


def in_send_window(now) -> bool:
    return SEND_FROM <= now.time() < SEND_UNTIL


def _names(people, key='name'):
    """«Ana, Laura y Sol» (y «y 3 más» si son muchas)."""
    names = [p[key] if isinstance(p, dict) else p for p in people]
    shown = names[:MAX_NAMES]
    rest = len(names) - len(shown)
    if rest:
        return f'{", ".join(shown)} y {rest} más'
    return shown[0] if len(shown) == 1 else f'{", ".join(shown[:-1])} y {shown[-1]}'


def _end(text):
    """Cierra la oración sin duplicar el punto de «Ana P.»."""
    return text if text.endswith('.') else f'{text}.'


def _plural(n, one, many):
    return f'{n} {one if n == 1 else many}'


def build_summary(data, today: date) -> dict:
    """Arma el resumen.

    data: sessions [{time, capacity, booked, waitlist, started}], health [{name, time, conditions, careful}],
    first_timers [{name, time}], birthdays [nombres], birthday_week (texto del lunes) y birthday_week_count, expiring [{name, days_left}], unmarked_yesterday (int),
    holidays [{date, name, suspended}], drifting {pending, back}, milestones [{name, count}], user_name.
    Devuelve {title, headline, items: [{icon, text, page, tone}], push}.
    """
    sessions = data.get('sessions') or []
    booked = sum(s['booked'] for s in sessions)
    capacity = sum(s['capacity'] or 0 for s in sessions)
    items = []

    if sessions:
        share = f' ({round(booked * 100 / capacity)}% de los lugares)' if capacity else ''
        headline = (f'Hoy hay {_plural(len(sessions), "clase", "clases")} con '
                    f'{_plural(booked, "reserva", "reservas")}{share}. La primera es a las {sessions[0]["time"]}.')
    else:
        headline = 'Hoy no hay clases.'

    full = [s for s in sessions if s['capacity'] and s['booked'] >= s['capacity']]
    waiting = sum(s.get('waitlist') or 0 for s in sessions)
    if full:
        text = f'{_plural(len(full), "clase llena", "clases llenas")}: {_names([s["time"] for s in full])}.'
        if waiting:
            text += f' {_plural(waiting, "persona espera", "personas esperan")} un lugar.'
        items.append({'icon': '🔥', 'text': text, 'page': 'admin-bookings', 'tone': 'good'})

    low = [s for s in sessions if not s.get('started') and s['capacity']
           and s['booked'] / s['capacity'] <= LOW_SHARE]
    if low:
        detail = _names([f'{s["time"]} ({s["booked"]} de {s["capacity"]})' for s in low])
        items.append({'icon': '📉', 'text': f'Clases con pocos anotados: {detail}. Podés ofrecer esos lugares desde Turnos.',
                      'page': 'admin-bookings', 'tone': 'warn'})

    health = data.get('health') or []
    if health:
        detail = _names([f'{h["name"]} a las {h["time"]} ({", ".join(h["conditions"]).lower()})' for h in health])
        careful = any(h.get('careful') for h in health)
        items.append({'icon': '🩺', 'text': f'Para tener en cuenta en clase: {detail}.'
                      + (' Alguna necesita cuidado especial.' if careful else ''),
                      'page': 'admin-bookings', 'tone': 'warn' if careful else 'info'})

    first = data.get('first_timers') or []
    if first:
        detail = _names([f'{p["name"]} ({p["time"]})' for p in first])
        items.append({'icon': '👋', 'text': f'{"Primera clase" if len(first) == 1 else "Primeras clases"}: {detail}. Recibilas con tiempo.',
                      'page': 'admin-bookings', 'tone': 'good'})

    birthdays = data.get('birthdays') or []
    week_line = data.get('birthday_week')
    if week_line:  # los lunes: la semana entera (incluye a quien cumple hoy)
        items.append({'icon': '🎂', 'text': week_line, 'page': 'admin-birthdays', 'tone': 'good'})
    elif birthdays:
        verb, cheer = ('cumple', '¡Saludala!') if len(birthdays) == 1 else ('cumplen', '¡Saludalas!')
        items.append({'icon': '🎂', 'text': f'{_end(f"Hoy {verb} {_names(birthdays)}")} {cheer}',
                      'page': 'admin-birthdays', 'tone': 'good'})

    milestones = data.get('milestones') or []
    if milestones:
        detail = _names([f'{m["name"]} llegó a {m["count"]} clases' for m in milestones])
        cheer = '¡Felicitala!' if len(milestones) == 1 else '¡Felicitalas!'
        items.append({'icon': '🎉', 'text': f'Ayer {detail}. {cheer}', 'page': 'admin-users', 'tone': 'good'})

    expiring = data.get('expiring') or []
    if expiring:
        lead = _plural(len(expiring), 'abono vence', 'abonos vencen')
        items.append({'icon': '⏳', 'text': _end(f'{lead} en los próximos {EXPIRING_DAYS} días: {_names(expiring)}'),
                      'page': 'admin-users', 'tone': 'warn'})

    drifting = data.get('drifting') or {}
    pending = int(drifting.get('pending') or 0)
    if pending:
        back = int(drifting.get('back') or 0)
        text = f'{_plural(pending, "alumna se está alejando", "alumnas se están alejando")}. Un mensaje a tiempo ayuda a que vuelva{"n" if pending > 1 else ""}.'
        if back:
            text += f' Este mes {"volvió" if back == 1 else "volvieron"} {back} después de tu mensaje.'
        items.append({'icon': '🌱', 'text': text, 'page': 'admin-drift', 'tone': 'warn'})

    unmarked = int(data.get('unmarked_yesterday') or 0)
    if unmarked:
        items.append({'icon': '✅', 'text': f'Ayer {"quedó" if unmarked == 1 else "quedaron"} '
                      f'{_plural(unmarked, "clase", "clases")} sin marcar quién vino.', 'page': 'admin-bookings', 'tone': 'info'})

    for holiday in data.get('holidays') or []:
        day = holiday['date']
        when = 'Mañana' if (day - today).days == 1 else f'El {_WEEKDAYS[day.weekday()]} {day.strftime("%d/%m")}'
        suspended = f': {_plural(holiday["suspended"], "clase suspendida", "clases suspendidas")}' if holiday.get('suspended') else ''
        items.append({'icon': '📅', 'text': f'{when} no hay clases ({holiday["name"]}){suspended}.',
                      'page': 'admin-schedules', 'tone': 'info'})

    first_name = (data.get('user_name') or '').split(' ')[0]
    return {
        'title': f'☀️ Buen día{", " + first_name if first_name else ""}',
        'headline': headline,
        'items': items,
        'push': push_text(len(sessions), booked, len(first), len(birthdays), len(expiring), len(health), pending,
                          int(data.get('birthday_week_count') or 0) if week_line else 0),
        'worth_sending': bool(sessions or items),
    }


def push_text(classes, booked, first, birthdays, expiring, health, drifting=0, week_birthdays=0) -> str:
    """«12 clases · 58 reservas. 2 primeras clases, 1 cumple y 3 abonos por vencer.» Sin nombres."""
    if not classes:
        lead = 'Hoy no hay clases.'
    else:
        lead = f'{_plural(classes, "clase", "clases")} · {_plural(booked, "reserva", "reservas")}.'
    extras = [x for x in (
        first and _plural(first, 'primera clase', 'primeras clases'),
        health and _plural(health, 'alumna para tener en cuenta', 'alumnas para tener en cuenta'),
        week_birthdays and _plural(week_birthdays, 'cumple esta semana', 'cumples esta semana'),
        not week_birthdays and birthdays and _plural(birthdays, 'cumple', 'cumples'),
        expiring and _plural(expiring, 'abono por vencer', 'abonos por vencer'),
        drifting and _plural(drifting, 'alumna para recuperar', 'alumnas para recuperar'),
    ) if x]
    if not extras:
        return lead
    tail = extras[0] if len(extras) == 1 else f'{", ".join(extras[:-1])} y {extras[-1]}'
    return f'{lead} {tail[0].upper()}{tail[1:]}.'
