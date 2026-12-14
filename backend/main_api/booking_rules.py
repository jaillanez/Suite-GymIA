"""Reglas de reserva: hora local del gimnasio, vigencia del abono y cancelación.

Sin Flask ni base de datos. `class_sessions.starts_at` se guarda en hora local sin zona,
así que todo se compara contra local_now(), nunca contra UTC.
"""
from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

GYM_TIMEZONE = ZoneInfo(os.getenv('GYM_TIMEZONE') or 'America/Argentina/Buenos_Aires')


def to_local_naive(value: datetime) -> datetime:
    """Con zona: convierte a hora local. Sin zona: ya es hora local."""
    if value.tzinfo is None:
        return value
    return value.astimezone(GYM_TIMEZONE).replace(tzinfo=None)


def local_now() -> datetime:
    return datetime.now(GYM_TIMEZONE).replace(tzinfo=None)


def booking_error(
    class_date: date,
    *,
    plan_status: str | None,
    plan_end: date | None,
    credits: int,
    credits_from: date | None,
    credits_until: date | None,
    unlimited: bool,
) -> str | None:
    """Motivo por el que el socio no puede reservar esa fecha, o None si puede.

    Cuenta la fecha de la clase, no la del día en que se reserva. `unlimited` indica que un abono
    libre cubre esa fecha. Los créditos valen hasta `credits_until` aunque el abono haya vencido:
    así el profesor puede dar clases de recuperación.
    """
    if plan_status == 'frozen':
        return 'Tu abono está congelado: reactivalo para reservar.'
    if unlimited:
        return None
    end = credits_until or plan_end
    if end and class_date > end:
        return f'Tu abono vence el {end.strftime("%d/%m/%Y")}: no podés reservar clases posteriores a esa fecha.'
    if credits_from and class_date < credits_from:
        return f'Tu abono empieza el {credits_from.strftime("%d/%m/%Y")}: no podés reservar clases anteriores a esa fecha.'
    if credits <= 0:
        return 'No tenés clases disponibles para reservar'
    return None


def can_cancel_without_penalty(starts_at: datetime, now: datetime, allowed_hours: int) -> bool:
    return (starts_at - now).total_seconds() >= max(allowed_hours, 0) * 3600
