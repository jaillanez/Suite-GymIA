"""Reglas puras del aviso automático por WhatsApp (API oficial de WhatsApp Cloud, de Meta).

Los mensajes que inicia el negocio tienen que usar una plantilla aprobada por Meta. La plantilla del aviso
de vencimiento recibe, en este orden, los parámetros del cuerpo:
    {{1}} nombre del alumno, {{2}} abono, {{3}} gimnasio, {{4}} fecha de vencimiento (dd/mm/aaaa).
Ejemplo de texto: «Hola {{1}}, tu abono {{2}} en {{3}} vence el {{4}}. Renovalo para seguir reservando.»
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

KIND_EXPIRY = 'expiry_reminder'
MAX_ATTEMPTS = 3
DEFAULT_LANGUAGE = 'es_AR'
DEFAULT_DAYS_BEFORE = 3
DEFAULT_SEND_HOUR = 10

_PHONE_ID_RE = re.compile(r'^\d{5,30}$')
_TEMPLATE_RE = re.compile(r'^[a-z0-9_]{1,512}$')
_LANGUAGE_RE = re.compile(r'^[a-z]{2,3}(_[A-Z]{2})?$')
_PARAM_LIMIT = 200


def _int_in(raw: Any, low: int, high: int) -> int | None:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if low <= value <= high else None


def _flag(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or '').strip().lower() in {'1', 'true', 'si', 'sí', 'on', 'yes'}


def validate_whatsapp_settings(data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Normaliza los campos presentes. Devuelve (valores, errores por campo). El token se valida aparte."""
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    if 'enabled' in data:
        values['enabled'] = _flag(data['enabled'])
    if 'phone_number_id' in data:
        phone_id = re.sub(r'\s', '', str(data['phone_number_id'] or ''))
        if phone_id and not _PHONE_ID_RE.match(phone_id):
            errors['phone_number_id'] = 'El Phone Number ID son solo números (lo da Meta en WhatsApp > Configuración de la API).'
        values['phone_number_id'] = phone_id or None
    if 'template_name' in data:
        template = str(data['template_name'] or '').strip()
        if template and not _TEMPLATE_RE.match(template):
            errors['template_name'] = 'Nombre de plantilla inválido: minúsculas, números y guion bajo, como en Meta.'
        values['template_name'] = template or None
    if 'template_language' in data:
        language = str(data['template_language'] or '').strip() or DEFAULT_LANGUAGE
        if not _LANGUAGE_RE.match(language):
            errors['template_language'] = 'Idioma inválido (ej.: es_AR o es).'
        values['template_language'] = language
    if 'days_before' in data:
        days = _int_in(data['days_before'], 1, 15)
        if days is None:
            errors['days_before'] = 'Entre 1 y 15 días.'
        values['days_before'] = days
    if 'send_hour' in data:
        hour = _int_in(data['send_hour'], 0, 23)
        if hour is None:
            errors['send_hour'] = 'Hora entre 0 y 23.'
        values['send_hour'] = hour
    return values, errors


def missing_for_enable(phone_number_id: str | None, has_token: bool, template_name: str | None) -> list[str]:
    """Qué falta cargar para poder activar el envío automático."""
    missing = []
    if not phone_number_id:
        missing.append('el Phone Number ID')
    if not has_token:
        missing.append('el token de acceso')
    if not template_name:
        missing.append('el nombre de la plantilla')
    return missing


def mask_token(token: str | None) -> str | None:
    """Solo los últimos 4 caracteres, para reconocer cuál está cargado sin mostrarlo."""
    if not token:
        return None
    return f'…{token[-4:]}' if len(token) > 8 else '…'


def _clean(text: Any, fallback: str) -> str:
    # Meta rechaza parámetros con saltos de línea, tabs o más de 4 espacios seguidos.
    value = ' '.join(str(text or '').split())
    return (value or fallback)[:_PARAM_LIMIT]


def reminder_params(first_name: str | None, plan: str | None, gym_name: str | None, end_date: date) -> list[str]:
    return [
        _clean(first_name, 'Hola'),
        _clean(plan, 'tu abono'),
        _clean(gym_name, 'el gimnasio'),
        end_date.strftime('%d/%m/%Y'),
    ]


def build_template_message(to: str, template_name: str, language: str, params: list[str]) -> dict[str, Any]:
    return {
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        'to': to,
        'type': 'template',
        'template': {
            'name': template_name,
            'language': {'code': language},
            'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': p} for p in params]}],
        },
    }


def parse_send_response(status_code: int, body: Any) -> tuple[bool, str | None, str | None]:
    """(enviado, id del mensaje, error legible) a partir de la respuesta de Meta."""
    if 200 <= status_code < 300 and isinstance(body, dict):
        messages = body.get('messages') or []
        if messages and isinstance(messages[0], dict) and messages[0].get('id'):
            return True, str(messages[0]['id']), None
        return False, None, 'Meta respondió sin id de mensaje'
    error = body.get('error') if isinstance(body, dict) else None
    if isinstance(error, dict):
        detail = (error.get('error_data') or {}).get('details') if isinstance(error.get('error_data'), dict) else None
        text = detail or error.get('message') or 'Error de Meta'
        code = error.get('code')
        return False, None, (f'{text} (código {code})' if code else text)[:500]
    return False, None, f'Respuesta inesperada de Meta (HTTP {status_code})'


def is_send_time(now: datetime, send_hour: int | None) -> bool:
    return now.hour >= (DEFAULT_SEND_HOUR if send_hour is None else send_hour)


def should_retry(status: str, attempts: int, last_attempt_at: datetime | None, now: datetime,
                 min_wait_minutes: int = 60) -> bool:
    """Un aviso fallido se reintenta hasta MAX_ATTEMPTS veces, con al menos una hora entre intentos."""
    if status != 'failed' or attempts >= MAX_ATTEMPTS:
        return False
    return not last_attempt_at or (now - last_attempt_at).total_seconds() >= min_wait_minutes * 60
