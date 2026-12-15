"""Reglas puras del ingreso: usuario (email o DNI), duración de la sesión y límite de intentos fallidos."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

_DNI_CLEAN_RE = re.compile(r'[\s.\-]')
_DNI_RE = re.compile(r'^[A-Z0-9]{5,15}$')

# Intentos fallidos tolerados por usuario y por conexión dentro de la ventana; después se espera.
MAX_FAILURES_PER_ACCOUNT = 8
MAX_FAILURES_PER_IP = 30
FAILURE_WINDOW = timedelta(minutes=15)


def parse_login_identifier(raw) -> tuple[str | None, str | None]:
    """('email', email) si tiene @, ('dni', dni normalizado) si parece un DNI, si no (None, None)."""
    text = str(raw or '').strip()
    if not text:
        return None, None
    if '@' in text:
        return 'email', text.lower()
    dni = _DNI_CLEAN_RE.sub('', text).upper()
    return ('dni', dni) if _DNI_RE.match(dni) else (None, None)


def session_lifetime(role: str | None, member_days: int, staff_hours: int) -> timedelta:
    """Alumnos: sesión larga en el celular. Admin y recepción: una jornada, porque manejan datos y plata."""
    if role in ('admin', 'recepcion'):
        return timedelta(hours=max(staff_hours, 1))
    return timedelta(days=max(member_days, 1))


def should_renew(issued_at: datetime, now: datetime, lifetime: timedelta) -> bool:
    """Se renueva cuando pasó más de un décimo de la vida del token (como mínimo una hora)."""
    return now - issued_at >= max(lifetime / 10, timedelta(hours=1))


def login_lock_remaining(failures: int, window_start: datetime | None, now: datetime, max_failures: int,
                         window: timedelta = FAILURE_WINDOW) -> int:
    """Segundos que faltan para volver a intentar, o 0 si se puede intentar."""
    if not window_start or now - window_start >= window or failures < max_failures:
        return 0
    return max(int((window_start + window - now).total_seconds()), 1)


def register_failure(failures: int, window_start: datetime | None, now: datetime,
                     window: timedelta = FAILURE_WINDOW) -> tuple[int, datetime]:
    """Nuevo (fallos, inicio de ventana) después de un intento fallido."""
    if not window_start or now - window_start >= window:
        return 1, now
    return failures + 1, window_start
