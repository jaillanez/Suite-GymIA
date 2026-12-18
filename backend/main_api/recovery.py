"""Reglas puras para recuperar clases: a quién ofrecerle un lugar que se liberó y qué decirle a cada uno.

Sin base de datos: app.py junta los datos y estas funciones deciden.
"""
from datetime import date, datetime, timedelta

# Un lugar se ofrece si la clase empieza entre 1 h y 48 h después: antes no se llega, después sobra tiempo.
OFFER_MIN_LEAD = timedelta(hours=1)
OFFER_MAX_LEAD = timedelta(hours=48)
OFFER_LIMIT = 8          # a cuántas alumnas se les ofrece cada lugar
DAILY_OFFER_CAP = 2      # ofertas por alumna por día, para no cansar
USUAL_WEEKS = 6          # semanas hacia atrás para saber si alguien suele venir a ese horario
USE_CLASSES_DAYS = 7     # aviso de clases sin usar cuando faltan estos días para que venzan

WEEKDAYS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


def should_offer_spot(starts_at: datetime, now: datetime) -> bool:
    lead = starts_at - now
    return OFFER_MIN_LEAD <= lead <= OFFER_MAX_LEAD


def same_slot(a: datetime, b: datetime) -> bool:
    """Mismo día de la semana y misma hora: «la de los jueves a las 18»."""
    return a.weekday() == b.weekday() and a.hour == b.hour and a.minute == b.minute


def urgency(classes_left, days_left) -> float:
    """Clases por usar por día que queda: cuanto más alto, más le sirve el lugar. Abono libre = 0."""
    if classes_left is None:
        return 0.0
    return classes_left / max(days_left, 1)


def rank_spot_candidates(candidates, limit=OFFER_LIMIT):
    """Ordena a quién ofrecer primero: quien suele venir a ese horario y después quien más clases tiene por usar.

    candidates: dicts con user_id, usual (veces que vino a ese horario), classes_left (None = libre), days_left.
    """
    ordered = sorted(
        candidates,
        key=lambda c: (-int(c.get('usual') or 0), -urgency(c.get('classes_left'), c.get('days_left') or 0), c['user_id']),
    )
    return ordered[:limit]


def classes_to_use(classes_left, unlimited, until, today: date):
    """Clases del abono que todavía no reservó y vencen pronto, o None si no hace falta avisar."""
    if unlimited or not classes_left or classes_left <= 0 or not until or until < today:
        return None
    days_left = (until - today).days
    return {
        'classes': int(classes_left),
        'until': until.isoformat(),
        'days_left': days_left,
        'urgent': days_left <= USE_CLASSES_DAYS,
    }


def when_label(starts_at: datetime, today: date) -> str:
    """«hoy a las 18:00», «mañana a las 9:30» o «el jueves 18/12 a las 18:00»."""
    time = starts_at.strftime('%H:%M')
    day = starts_at.date()
    if day == today:
        return f'hoy a las {time}'
    if day == today + timedelta(days=1):
        return f'mañana a las {time}'
    return f'el {WEEKDAYS[day.weekday()]} {day.strftime("%d/%m")} a las {time}'


def _place(class_type, branch_name):
    return f'{class_type} ({branch_name})' if branch_name else class_type


def promoted_message(class_type, starts_at, today, branch_name=None):
    return {
        'title': '¡Entraste a la clase! 🎉',
        'body': f'Se liberó un lugar en {_place(class_type, branch_name)} {when_label(starts_at, today)} '
                'y ya tenés tu lugar: pasaste de la lista de espera a la clase.',
    }


def spot_offer_message(class_type, starts_at, today, branch_name=None):
    return {
        'title': 'Se liberó un lugar',
        'body': f'{_place(class_type, branch_name)} {when_label(starts_at, today)}. '
                'Tocá para reservarlo antes que otra persona.',
    }


def suspended_message(class_type, starts_at, today, refunded, branch_name=None):
    tail = ' Te devolvimos la clase para que la uses otro día.' if refunded else ''
    return {
        'title': 'Se suspendió una clase',
        'body': f'La clase de {_place(class_type, branch_name)} {when_label(starts_at, today)} se suspendió.{tail}',
    }


def use_classes_message(classes, until: date, today: date):
    days = (until - today).days
    plural = 'clases' if classes != 1 else 'clase'
    deadline = 'hoy' if days == 0 else 'mañana' if days == 1 else f'el {until.strftime("%d/%m")}'
    return {
        'title': f'Te {"quedan" if classes != 1 else "queda"} {classes} {plural} por usar',
        'body': f'Tu abono vence {deadline}. Reservá antes así no las perdés.',
    }


def whatsapp_offer_text(name, class_type, starts_at, today, gym_name, branch_name=None):
    """Mensaje para que el estudio ofrezca el lugar a mano por WhatsApp."""
    first = (name or '').split(' ')[0]
    hello = f'¡Hola {first}!' if first else '¡Hola!'
    return (f'{hello} Se liberó un lugar en {_place(class_type, branch_name)} {when_label(starts_at, today)} '
            f'en {gym_name}. ¿Querés que te anote? Respondé este mensaje y te lo guardo 😊')


def is_last_paid_class(credit_source, credits_left, unlimited, upcoming_credits):
    """True si la reserva gastó la última clase paga: no queda nada en el abono ni en una renovación ya cargada.

    `upcoming_credits` son las clases de renovaciones que todavía no empezaron (None = renovación libre).
    """
    if not credit_source or unlimited:
        return False
    if any(c is None or c > 0 for c in upcoming_credits):
        return False
    return int(credits_left or 0) <= 0


# Próxima clase sugerida: cuánto historial mirar, hasta cuándo buscar y con cuánta anticipación.
SUGGEST_LOOKBACK = timedelta(weeks=8)
SUGGEST_AHEAD = timedelta(days=35)  # alcanza a saltar dos semanas de feriados (Navidad y Año Nuevo)
SUGGEST_MIN_LEAD = timedelta(hours=1)
_WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábados', 'domingos')


def _slot(item):
    when = item['starts_at']
    return when.weekday(), when.hour, when.minute, item['class_type'], item.get('branch_id')


def suggest_next_class(history, upcoming, now: datetime):
    """La próxima clase que conviene ofrecerle, según el horario que más reserva.

    history: reservas de la alumna (dicts con starts_at, class_type, branch_id), pasadas y futuras.
    upcoming: clases que puede ver (dicts con session_id, starts_at, class_type, branch_id, free, booked).
    Devuelve (clase, veces que reservó ese horario) o None. Busca la más cercana de su horario más repetido
    que no tenga reservada y con lugar; si ese horario no tiene, prueba con el siguiente.
    """
    counts = {}
    for item in history:
        counts[_slot(item)] = counts.get(_slot(item), 0) + 1
    if not counts:
        return None
    earliest = now + SUGGEST_MIN_LEAD
    options = sorted(
        (c for c in upcoming
         if _slot(c) in counts and not c.get('booked') and (c.get('free') or 0) > 0 and c['starts_at'] >= earliest),
        key=lambda c: (-counts[_slot(c)], c['starts_at']),
    )
    return (options[0], counts[_slot(options[0])]) if options else None


def suggestion_reason(starts_at: datetime, class_type, times):
    """«Como venís los viernes a las 16:00» / «Como reservaste Pilates Reformer el viernes a las 16:00»."""
    day = _WEEKDAYS[starts_at.weekday()]
    hour = starts_at.strftime('%H:%M')
    if times > 1:
        return f'Como venís los {day} a las {hour}'
    singular = day[:-1] if day.endswith('s') and day not in ('lunes', 'martes', 'miércoles', 'jueves', 'viernes') else day
    return f'Como reservaste {class_type} el {singular} a las {hour}'
