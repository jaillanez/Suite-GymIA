"""Cuentas del «Resumen» del panel: ocupación por día y por sucursal, y estado de los alumnos. Sin base de datos."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

WEEKDAY_SHORT = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')
RENEW_SOON_DAYS = 7


def percent(booked: int, capacity: int) -> int | None:
    """Ocupación entera de 0 a 100, o None si no hubo lugares (día sin clases)."""
    if capacity <= 0:
        return None
    return min(round(booked * 100 / capacity), 100)


def occupancy_by_day(sessions: Iterable[dict[str, Any]], start: date, days: int = 7) -> list[dict[str, Any]]:
    """Lugares y reservas de cada día desde `start`. Cada clase: {'day': date, 'capacity': int, 'booked': int}."""
    totals = {start + timedelta(days=i): [0, 0] for i in range(days)}
    for item in sessions:
        bucket = totals.get(item['day'])
        if bucket is not None:
            bucket[0] += item['capacity']
            bucket[1] += min(item['booked'], item['capacity'])
    return [{
        'date': day.isoformat(),
        'label': 'Hoy' if day == start else WEEKDAY_SHORT[day.weekday()],
        'capacity': capacity,
        'booked': booked,
        'percent': percent(booked, capacity),
    } for day, (capacity, booked) in totals.items()]


def occupancy_by_group(sessions: Iterable[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Ocupación agrupada (por sucursal o tipo de clase), de mayor a menor."""
    groups: dict[str, list[int]] = {}
    for item in sessions:
        name = item.get(key) or 'Sin sucursal'
        bucket = groups.setdefault(name, [0, 0])
        bucket[0] += item['capacity']
        bucket[1] += min(item['booked'], item['capacity'])
    rows = [{'name': name, 'capacity': c, 'booked': b, 'percent': percent(b, c)} for name, (c, b) in groups.items()]
    return sorted(rows, key=lambda row: (-(row['percent'] or 0), row['name']))


def member_status(member: dict[str, Any], today: date) -> str:
    """Estado para los filtros de Alumnos.

    sin_abono: sin abono o vencido · por_renovar: vence dentro de 7 días · sin_clases: abono vigente
    con tope y sin clases para reservar · al_dia: el resto.
    """
    end = member.get('plan_end_date')
    if member.get('plan_status') != 'active' or not end or end < today:
        return 'sin_abono'
    if end <= today + timedelta(days=RENEW_SOON_DAYS):
        return 'por_renovar'
    if not member.get('unlimited') and int(member.get('class_credits') or 0) <= 0:
        return 'sin_clases'
    return 'al_dia'


def absence_percent(marks: Iterable[bool]) -> int | None:
    """Porcentaje de faltas entre las asistencias marcadas, o None si no se marcó ninguna."""
    marks = list(marks)
    if not marks:
        return None
    return round(sum(1 for mark in marks if mark is False) * 100 / len(marks))
