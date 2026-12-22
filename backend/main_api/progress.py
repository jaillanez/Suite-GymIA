"""Avances de la alumna: foto del antes y después, 3 preguntas de cómo se siente y festejo de clases cumplidas.

Reglas puras, sin Flask ni base de datos. Las fotos son datos sensibles: por defecto las ve solo la alumna;
el estudio las ve si ella elige compartir. Los textos de las notificaciones nunca llevan fotos ni datos de salud.
"""
from __future__ import annotations

from datetime import date, timedelta

FIRST_CHECK_DAYS = 90    # el primer control de avance, a los 3 meses de la foto del antes...
NEXT_CHECK_DAYS = 150    # ...y después cada 5 meses
NOTE_MAX = 300
MILESTONES = (10, 25, 50, 100, 150, 200, 300, 400, 500)

# De 1 a 5, siempre «más es mejor», para que la comparación se lea igual en las tres.
QUESTIONS = (
    {'key': 'back', 'label': '¿Cómo está tu espalda?', 'low': 'Con mucho dolor', 'high': 'Sin dolor', 'short': 'Espalda'},
    {'key': 'energy', 'label': '¿Cómo está tu energía?', 'low': 'Muy baja', 'high': 'Muy alta', 'short': 'Energía'},
    {'key': 'flexibility', 'label': '¿Cómo está tu flexibilidad?', 'low': 'Muy rígida', 'high': 'Muy flexible', 'short': 'Flexibilidad'},
)
QUESTION_KEYS = tuple(q['key'] for q in QUESTIONS)


def validate_check(data: dict, has_photo: bool) -> tuple[dict, dict]:
    """Respuestas de un control. Cada pregunta es opcional (1 a 5); hace falta la foto o al menos una respuesta."""
    values, errors = {}, {}
    for key in QUESTION_KEYS:
        raw = data.get(key)
        if raw in (None, ''):
            values[key] = None
            continue
        try:
            number = int(str(raw).strip())
        except ValueError:
            number = 0
        if not 1 <= number <= 5:
            errors[key] = 'Elegí un valor del 1 al 5.'
        else:
            values[key] = number
    note = ' '.join(str(data.get('note') or '').split())
    if len(note) > NOTE_MAX:
        errors['note'] = f'La nota puede tener hasta {NOTE_MAX} letras.'
    values['note'] = note or None
    if not errors and not has_photo and all(values[k] is None for k in QUESTION_KEYS):
        errors['photo'] = 'Subí una foto o contestá al menos una pregunta.'
    return values, errors


def next_due(check_dates: list[date]) -> date | None:
    """Cuándo toca el próximo control. Sin controles, no hay fecha (falta la foto del antes)."""
    if not check_dates:
        return None
    last = max(check_dates)
    return last + timedelta(days=FIRST_CHECK_DAYS if len(check_dates) == 1 else NEXT_CHECK_DAYS)


def is_due(check_dates: list[date], today: date) -> bool:
    due = next_due(check_dates)
    return bool(due and today >= due)


def months_between(start: date, end: date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day))


def comparison(first: dict, last: dict) -> list[dict]:
    """Cómo cambió cada respuesta entre el primer control y el último: [{key, short, before, after, change}]."""
    if not first or not last or first is last:
        return []
    rows = []
    for q in QUESTIONS:
        before, after = first.get(q['key']), last.get(q['key'])
        if before is None or after is None:
            continue
        rows.append({'key': q['key'], 'short': q['short'], 'before': before, 'after': after,
                     'change': 'mejor' if after > before else ('igual' if after == before else 'peor')})
    return rows


def next_milestone(count: int) -> int | None:
    return next((m for m in MILESTONES if m > count), None)


def reached_milestone(before: int, after: int) -> int | None:
    """El festejo que cruzó al pasar de `before` a `after` clases (el más alto, si cruzó varios)."""
    crossed = [m for m in MILESTONES if before < m <= after]
    return crossed[-1] if crossed else None


def fresh_milestone(count: int, slack: int = 2) -> int | None:
    """La marca que acaba de cruzar (hasta `slack` clases después). Evita festejos atrasados al encender la función."""
    reached = reached_milestone(0, count)
    return reached if reached and count - reached <= slack else None


def milestone_message(count: int, gym_name: str | None) -> dict:
    gym = ' '.join(str(gym_name or '').split()) or 'el estudio'
    return {'title': f'🎉 ¡{count} clases!', 'body': f'Llegaste a {count} clases en {gym}. ¡Gracias por ser parte!'}


def reminder_message(check_count: int, months: int) -> dict:
    """Notificación del control de avance: sin fotos ni respuestas, se ve en la pantalla bloqueada."""
    since = f'Pasaron {months} meses' if months > 1 else 'Pasó un tiempo'
    lead = 'desde tu foto del antes' if check_count == 1 else 'desde tu último control'
    return {'title': '📸 ¿Sacamos tu foto de avance?', 'body': f'{since} {lead}: mirá cuánto avanzaste.'}
