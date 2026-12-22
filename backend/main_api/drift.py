"""Alumnas que se están alejando: quién dejó de venir y qué conviene decirle. Reglas puras, sin IA.

app.py junta la historia de cada alumna (clases pasadas con su asistencia, si tiene una reserva próxima,
su abono y el último contacto del estudio) y estas funciones deciden si aparece en la lista, por qué,
con qué prioridad y qué mensaje de WhatsApp le proponemos.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta

AWAY_DAYS = 14          # sin venir desde hace 14 días ya llama la atención...
LONG_AWAY_DAYS = 21     # ...y desde 21 es prioridad
ONE_VISIT_DAYS = 7      # vino una sola vez y pasó una semana
EXPIRED_WINDOW = 30     # abono vencido hace hasta 30 días (después ya es ex alumna)
WINDOW = 28             # para comparar este mes con el anterior
DROP_MIN_BEFORE = 4     # la baja cuenta si antes venía al menos 4 veces en 28 días
CONTACT_QUIET_DAYS = 10 # después de escribirle, la dejamos tranquila unos días
UNUSED_DAYS = 7
UNUSED_MIN = 3
HIGH_SCORE = 3

_WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')


def _plural(n, one, many):
    return f'{n} {one if n == 1 else many}'


def _came(visit):
    """Una clase pasada cuenta como «vino» salvo que el estudio haya marcado «Faltó»."""
    return visit.get('attended') is not False


def usual_slot(visits):
    """El horario que más repite («martes 18:00»), si lo repitió al menos dos veces."""
    slots = Counter((v['at'].weekday(), v['at'].strftime('%H:%M')) for v in visits if _came(v))
    if not slots:
        return None
    (weekday, hour), count = slots.most_common(1)[0]
    return f'{_WEEKDAYS[weekday]} {hour}' if count >= 2 else None


def assess(member, today: date, tracking_start: date | None):
    """Decide si la alumna se está alejando.

    member: visits [{at: datetime, attended: True|False|None}] (clases ya empezadas y confirmadas de los
    últimos meses), last_ever (date de la última clase a la que vino, aunque sea más vieja), total_came (int),
    has_upcoming (bool), plan_status, plan_end_date, renewed (bool), membership_start,
    credits_left (int|None), unlimited (bool), last_contact (date|None).
    tracking_start: desde cuándo el estudio usa Alma para reservar (la primera clase con reservas).
    Devuelve None si está bien, o {level, score, reasons: [{key, text}], days_away, last_visit, slot, contacted}.
    """
    if member.get('has_upcoming') or member.get('plan_status') == 'frozen':
        return None
    visits = sorted(member.get('visits') or [], key=lambda v: v['at'])
    came = [v for v in visits if _came(v)]
    plan_end = member.get('plan_end_date')
    expired_days = (today - plan_end).days if plan_end and plan_end < today else None
    if expired_days is not None and (expired_days > EXPIRED_WINDOW or member.get('renewed')):
        return None  # hace mucho que se fue, o ya renovó y le falta empezar
    if expired_days is None and member.get('plan_status') not in (None, 'active'):
        return None

    reasons = []
    score = 0
    last_visit = came[-1]['at'].date() if came else member.get('last_ever')
    total = max(member.get('total_came') or 0, len(came))
    days_away = None

    if expired_days is not None:
        reasons.append({'key': 'vencido', 'text': f'Se le venció el abono hace {_plural(expired_days, "día", "días")} y no renovó.'})
        score += 3

    if total == 1 and last_visit and (today - last_visit).days >= ONE_VISIT_DAYS:
        days_away = (today - last_visit).days
        reasons.append({'key': 'una_vez', 'text': f'Vino una sola vez, hace {_plural(days_away, "día", "días")}, y no volvió a reservar.'})
        score += 2
    elif last_visit:
        days_away = (today - last_visit).days
        if days_away >= AWAY_DAYS:
            reasons.append({'key': 'sin_venir', 'text': f'Hace {days_away} días que no viene.'})
            score += 3 if days_away >= LONG_AWAY_DAYS else 2
    else:
        joined = member.get('membership_start')
        since = max(d for d in (joined, tracking_start) if d) if (joined or tracking_start) else None
        if since and (today - since).days >= AWAY_DAYS:
            days_away = (today - since).days
            if tracking_start and (not joined or joined <= tracking_start):
                text = f'No reservó ninguna clase desde que el estudio usa la app (hace {days_away} días).'
            else:
                text = f'Se anotó hace {days_away} días y todavía no vino a ninguna clase.'
            reasons.append({'key': 'nunca', 'text': text})
            score += 2

    last_two = visits[-2:]
    if len(last_two) == 2 and all(v.get('attended') is False for v in last_two):
        reasons.append({'key': 'faltas', 'text': 'Faltó a sus últimas 2 clases sin avisar.'})
        score += 2

    recent = sum(1 for v in came if (today - v['at'].date()).days < WINDOW)
    before = sum(1 for v in came if WINDOW <= (today - v['at'].date()).days < 2 * WINDOW)
    if before >= DROP_MIN_BEFORE and recent * 2 <= before and not any(r['key'] == 'sin_venir' for r in reasons):
        reasons.append({'key': 'baja', 'text': f'Vino {_plural(recent, "vez", "veces")} en las últimas 4 semanas; las 4 anteriores, {before}.'})
        score += 2

    credits = member.get('credits_left')
    if (plan_end and expired_days is None and not member.get('unlimited') and credits and credits >= UNUSED_MIN
            and (plan_end - today).days <= UNUSED_DAYS):
        left = (plan_end - today).days
        when = 'hoy' if left == 0 else f'en {_plural(left, "día", "días")}'
        reasons.append({'key': 'sin_usar', 'text': f'Le quedan {credits} clases sin usar y el abono vence {when}.'})
        score += 1

    if score < 2:
        return None
    contact = member.get('last_contact')
    contacted = bool(contact and (today - contact).days < CONTACT_QUIET_DAYS)
    return {
        'level': 'alta' if score >= HIGH_SCORE else 'media',
        'score': score,
        'reasons': reasons,
        'days_away': days_away,
        'last_visit': last_visit,
        'slot': usual_slot(visits),
        'contacted': contacted,
    }


def sort_key(item):
    """Primero las que no contactamos, después la prioridad y los días sin venir."""
    return (item['contacted'], -item['score'], -(item['days_away'] or 0))


def message(first_name, gym_name, result, plan_end: date | None = None):
    """Texto de WhatsApp cálido y corto. Nunca menciona faltas ni datos de salud."""
    name = ' '.join(str(first_name or '').split()).split(' ')[0] or ''
    hello = f'¡Hola {name}!' if name else '¡Hola!'
    gym = ' '.join(str(gym_name or '').split()) or 'el estudio'
    keys = {r['key'] for r in result['reasons']}
    slot = result.get('slot')
    offer = f'¿Te reservo el {slot} como siempre?' if slot else '¿Te reservo una clase esta semana?'
    if 'vencido' in keys:
        ended = f' el {plan_end.strftime("%d/%m")}' if plan_end else ''
        return f'{hello} ¿Cómo estás? Te extrañamos en {gym} 💛 Tu abono venció{ended}. Si querés seguir, te lo renovamos. {offer}'
    if 'una_vez' in keys:
        return (f'{hello} ¿Cómo te sentiste después de tu primera clase en {gym}? '
                'Nos encantaría verte de nuevo. ¿Te reservo un lugar esta semana?')
    if 'nunca' in keys:
        return f'{hello} Te escribimos de {gym} 💛 ¿Querés que te ayudemos a reservar tu primera clase?'
    if 'baja' in keys and 'sin_venir' not in keys:
        return f'{hello} ¿Cómo estás? Te extrañamos más seguido en {gym} 💛 {offer}'
    if keys == {'sin_usar'}:
        return f'{hello} Te escribimos de {gym}: te quedan clases de tu abono para usar. {offer}'
    return f'{hello} ¿Cómo estás? Hace unos días que no te vemos por {gym} y te extrañamos 💛 {offer}'


def came_back(contacted_at: datetime, booked_after: list[datetime]) -> bool:
    """Volvió si reservó algo después de que el estudio le escribió."""
    return any(b > contacted_at for b in booked_after)


def recent_cutoff(today: date) -> date:
    """Desde cuándo traemos el detalle de clases (las dos ventanas de comparación y un margen)."""
    return today - timedelta(days=2 * WINDOW + 7)
