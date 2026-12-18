"""Primera visita: unas preguntas a la alumna y una recomendación de profe, frecuencia y clases. Reglas puras.

No usa IA ni pide peso o altura. Las respuestas se cruzan con las especialidades que el estudio cargó en la ficha de
cada profe («Profesores»): el estudio decide quién atiende qué, estas reglas solo hacen el cruce.
"""
from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta

NOTES_MAX = 300
RECOMMEND_AHEAD = timedelta(days=14)
RECOMMEND_MIN_LEAD = timedelta(hours=2)
MAX_CLASSES = 3

GOALS = {
    'postura': 'Mejorar la postura y aliviar la espalda',
    'fuerza': 'Tonificar y ganar fuerza',
    'flexibilidad': 'Ganar flexibilidad y movilidad',
    'lesion': 'Recuperarme de una lesión',
    'embarazo': 'Acompañar mi embarazo o posparto',
    'bienestar': 'Bajar el estrés y sentirme mejor',
    'deporte': 'Complementar otro deporte',
}
CONDITIONS = {
    'ninguna': 'Nada en particular',
    'espalda': 'Dolor de espalda o cuello',
    'articulaciones': 'Rodillas, cadera u hombros',
    'operacion': 'Una operación reciente',
    'embarazo': 'Estoy embarazada',
    'posparto': 'Tuve un bebé hace poco',
    'otra': 'Otra (la cuento abajo)',
}
EXPERIENCE = {
    'nunca': 'Nunca hice pilates',
    'poco': 'Hice algunas clases',
    'seguido': 'Hago pilates seguido',
}
AGES = {
    'menos30': 'Menos de 30',
    '30a45': 'De 30 a 45',
    '46a60': 'De 46 a 60',
    'mas60': 'Más de 60',
}
TIMES = {
    'manana': 'A la mañana',
    'tarde': 'A la tarde',
    'noche': 'A la noche',
}

QUESTIONS = [
    {'key': 'goal', 'label': '¿Qué te gustaría lograr?', 'options': GOALS, 'multiple': False},
    {'key': 'conditions', 'label': '¿Tenés alguna molestia o situación a tener en cuenta?', 'options': CONDITIONS,
     'multiple': True},
    {'key': 'experience', 'label': '¿Hiciste pilates antes?', 'options': EXPERIENCE, 'multiple': False},
    {'key': 'age_range', 'label': '¿Qué edad tenés?', 'options': AGES, 'multiple': False},
    {'key': 'preferred_times', 'label': '¿Cuándo te queda mejor venir?', 'options': TIMES, 'multiple': True},
]

# Respuesta → especialidad del profe que le conviene y cuánto pesa. Los nombres son los sugeridos en «Profesores»;
# se comparan sin mayúsculas ni tildes.
SPECIALTY_RULES = [
    (lambda a: 'embarazo' in a['conditions'] or a['goal'] == 'embarazo', 'Embarazadas', 4),
    (lambda a: 'posparto' in a['conditions'], 'Suelo pélvico', 4),
    (lambda a: 'espalda' in a['conditions'] or a['goal'] == 'postura', 'Espalda y postura', 3),
    (lambda a: a['goal'] == 'lesion' or {'articulaciones', 'operacion'} & set(a['conditions']), 'Rehabilitación', 3),
    (lambda a: a['age_range'] == 'mas60', 'Adultos mayores', 3),
    (lambda a: a['age_range'] == '46a60', 'Adultos mayores', 1),
    (lambda a: a['experience'] == 'nunca', 'Principiantes', 2),
    (lambda a: a['experience'] == 'seguido', 'Avanzado', 1),
    (lambda a: a['goal'] == 'deporte', 'Deportistas', 2),
]
CAREFUL = {'embarazo', 'posparto', 'operacion'}


def _key(text) -> str:
    plain = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode()
    return ' '.join(plain.split()).casefold()


def _one(value, options):
    value = str(value or '').strip()
    return value if value in options else None


def _many(value, options):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [v for v in options if v in {str(x).strip() for x in value}]


def validate_intake(data) -> tuple[dict, dict]:
    """(respuestas limpias, errores). Objetivo, experiencia y edad son obligatorias; el resto puede quedar vacío."""
    errors = {}
    clean = {
        'goal': _one(data.get('goal'), GOALS),
        'conditions': _many(data.get('conditions'), CONDITIONS),
        'experience': _one(data.get('experience'), EXPERIENCE),
        'age_range': _one(data.get('age_range'), AGES),
        'preferred_times': _many(data.get('preferred_times'), TIMES),
        'notes': ' '.join(str(data.get('notes') or '').split()),
    }
    if len(clean['conditions']) > 1 and 'ninguna' in clean['conditions']:
        clean['conditions'].remove('ninguna')
    for key, message in (('goal', 'Elegí qué te gustaría lograr'), ('experience', 'Contanos si hiciste pilates'),
                         ('age_range', 'Elegí tu edad')):
        if not clean[key]:
            errors[key] = message
    if len(clean['notes']) > NOTES_MAX:
        errors['notes'] = f'El comentario puede tener hasta {NOTES_MAX} letras'
    return clean, errors


def wanted_specialties(answers) -> dict[str, int]:
    """Especialidades que le convienen, con su peso (la más importante pesa más)."""
    wanted = {}
    for rule, specialty, weight in SPECIALTY_RULES:
        if rule(answers):
            wanted[specialty] = max(wanted.get(specialty, 0), weight)
    return wanted


def rank_instructors(answers, instructors):
    """Profes ordenados por cuánto encajan sus especialidades. instructors: dicts con name y specialties.

    Devuelve dicts con name, specialties, bio, matched (las especialidades que coinciden) y score; solo los que
    coinciden en algo.
    """
    wanted = {_key(s): (s, w) for s, w in wanted_specialties(answers).items()}
    ranked = []
    for teacher in instructors:
        matched = [s for s in teacher.get('specialties') or [] if _key(s) in wanted]
        score = sum(wanted[_key(s)][1] for s in matched)
        if score:
            ranked.append({**teacher, 'matched': matched, 'score': score})
    return sorted(ranked, key=lambda t: (-t['score'], _key(t['name'])))


def time_of_day(starts_at: datetime) -> str:
    if starts_at.hour < 12:
        return 'manana'
    return 'tarde' if starts_at.hour < 18 else 'noche'


def recommend_classes(answers, ranked, sessions, now: datetime):
    """Hasta tres clases para empezar, con lugar y en días distintos. Devuelve (clases, ¿respetan su horario?).

    Prioridad: el profe que mejor encaja en su horario; si no da clases en ese horario, el mismo profe a otra hora
    (la especialidad pesa más); después cualquier profe en su horario; y si no, lo que haya.
    sessions: dicts con session_id, starts_at, instructor, free, booked.
    """
    scores = {_key(t['name']): t['score'] for t in ranked}
    best = max(scores.values(), default=0)
    times = set(answers.get('preferred_times') or [])
    open_ones = [s for s in sessions
                 if not s.get('booked') and (s.get('free') or 0) > 0
                 and now + RECOMMEND_MIN_LEAD <= s['starts_at'] <= now + RECOMMEND_AHEAD]
    in_time = [s for s in open_ones if not times or time_of_day(s['starts_at']) in times]
    top = [s for s in open_ones if best and scores.get(_key(s.get('instructor')), 0) == best]
    top_in_time = [s for s in top if s in in_time]
    options, time_ok = next(((o, ok) for o, ok in ((top_in_time, True), (top, False), (in_time, True),
                                                   (open_ones, False)) if o), ([], True))
    chosen, days = [], set()
    for session in sorted(options, key=lambda s: s['starts_at']):
        if session['starts_at'].date() in days:
            continue
        chosen.append(session)
        days.add(session['starts_at'].date())
        if len(chosen) >= MAX_CLASSES:
            break
    return chosen, time_ok or not times


def advice(answers) -> list[str]:
    """Consejos cortos según las respuestas: cuántas veces venir y qué avisar."""
    tips = []
    if answers['experience'] == 'nunca':
        tips.append('Para empezar, con 2 clases por semana alcanza: el cuerpo se acostumbra rápido.')
    elif answers['experience'] == 'poco':
        tips.append('Con 2 o 3 clases por semana vas a notar el cambio en pocas semanas.')
    else:
        tips.append('Con 3 clases por semana mantenés y seguís avanzando.')
    if CAREFUL & set(answers['conditions']):
        tips.append('Antes de empezar, consultá con tu médico y contale a tu profe en la primera clase.')
    elif set(answers['conditions']) - {'ninguna'}:
        tips.append('Contale a tu profe sobre tu molestia antes de la primera clase: adapta los ejercicios.')
    return tips


def summary(answers) -> dict:
    """Las respuestas con su texto, para mostrarlas al estudio."""
    return {
        'goal': GOALS.get(answers.get('goal'), ''),
        'conditions': [CONDITIONS[c] for c in answers.get('conditions') or [] if c in CONDITIONS],
        'experience': EXPERIENCE.get(answers.get('experience'), ''),
        'age_range': AGES.get(answers.get('age_range'), ''),
        'preferred_times': [TIMES[t] for t in answers.get('preferred_times') or [] if t in TIMES],
        'notes': answers.get('notes') or '',
        'careful': bool(CAREFUL & set(answers.get('conditions') or [])),
    }
