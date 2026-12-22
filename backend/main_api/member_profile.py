"""Ficha del socio: validación de cambios hechos por el admin y estados derivados.

Sin Flask ni base de datos. La unicidad (email global, DNI por gimnasio), los permisos
y la persistencia quedan en los endpoints de app.py.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from member_import import is_valid_dni, is_valid_email, normalize_dni, parse_date

MIN_PASSWORD_LENGTH = 8
CERTIFICATE_EXPIRING_DAYS = 30

# campo -> (largo máximo, obligatorio)
_TEXT_FIELDS = {
    'name': (100, True),
    'last_name': (100, False),
    'phone': (50, False),
    'plan': (50, False),
    'notes': (2000, False),
}
_DATE_FIELDS = ('birth_date', 'medical_certificate_until', 'plan_end_date', 'membership_start')
EDITABLE_FIELDS = frozenset(_TEXT_FIELDS) | frozenset(_DATE_FIELDS) | {'email', 'dni'}

_LABELS = {
    'name': 'Nombre', 'last_name': 'Apellido', 'phone': 'Teléfono', 'plan': 'Abono', 'notes': 'Notas',
    'email': 'Email', 'dni': 'DNI', 'birth_date': 'Fecha de nacimiento',
    'medical_certificate_until': 'Vencimiento del certificado médico',
    'plan_end_date': 'Vencimiento del abono', 'membership_start': 'Fecha de alta',
}


def validate_member_update(data: dict[str, Any], today: date | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """Devuelve (cambios normalizados, errores por campo). Solo considera campos presentes en `data`."""
    today = today or date.today()
    changes: dict[str, Any] = {}
    errors: dict[str, str] = {}

    for key in data:
        if key not in EDITABLE_FIELDS:
            errors[key] = 'Campo no editable.'

    for key, (max_len, required) in _TEXT_FIELDS.items():
        if key not in data:
            continue
        value = str(data[key] or '').strip()
        if required and not value:
            errors[key] = f'{_LABELS[key]} es obligatorio.'
        elif len(value) > max_len:
            errors[key] = f'{_LABELS[key]}: máximo {max_len} caracteres.'
        else:
            changes[key] = value or None

    if 'email' in data:
        email = str(data['email'] or '').strip().lower()
        if email and not is_valid_email(email):
            errors['email'] = 'Email inválido.'
        elif len(email) > 120:
            errors['email'] = 'Email: máximo 120 caracteres.'
        else:
            changes['email'] = email or None

    if 'dni' in data:
        dni = normalize_dni(data['dni'])
        if dni and not is_valid_dni(dni):
            errors['dni'] = 'DNI inválido: solo letras y números, entre 5 y 15 caracteres.'
        else:
            changes['dni'] = dni

    for key in _DATE_FIELDS:
        if key not in data:
            continue
        try:
            changes[key] = parse_date(data[key])
        except ValueError:
            errors[key] = f'{_LABELS[key]}: fecha inválida.'
    birth = changes.get('birth_date')
    if birth and (birth > today or birth.year < 1900):
        errors['birth_date'] = 'Fecha de nacimiento fuera de rango.'
        changes.pop('birth_date', None)

    return changes, errors


def validate_self_details(data: dict[str, Any], today: date | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """Lo que la alumna carga sola (al inscribirse o en «Mi cuenta»): su cumpleaños y su celular.
    Un valor vacío borra el dato. Devuelve (cambios, errores por campo)."""
    today = today or date.today()
    changes: dict[str, Any] = {}
    errors: dict[str, str] = {}
    if 'birth_date' in data:
        try:
            birth = parse_date(data['birth_date'])
        except ValueError:
            errors['birth_date'] = 'La fecha de cumpleaños no es válida.'
        else:
            age = age_on(birth, today) if birth else None
            if birth and (birth > today or age is None or not 3 <= age <= 110):
                errors['birth_date'] = 'Revisá la fecha de cumpleaños (con el año en que naciste).'
            else:
                changes['birth_date'] = birth
    if 'phone' in data:
        phone = ' '.join(str(data['phone'] or '').split())
        digits = re.sub(r'\D', '', phone)
        if not phone:
            changes['phone'] = None
        elif len(phone) > 50 or not 8 <= len(digits) <= 15 or re.search(r'[^\d\s()+\-.]', phone):
            errors['phone'] = 'Revisá el celular: con característica, por ejemplo 264 471-4106.'
        else:
            changes['phone'] = phone
    return changes, errors


def plan_status_for(end_date: date | None, current_status: str | None, today: date | None = None) -> str | None:
    """Estado del abono tras cambiar el vencimiento. Un abono congelado no se toca."""
    if current_status == 'frozen':
        return current_status
    today = today or date.today()
    return 'inactive' if end_date and end_date < today else 'active'


def medical_certificate_status(until: date | None, today: date | None = None) -> str:
    """missing | expired | expiring (vence en ≤30 días) | valid"""
    if not until:
        return 'missing'
    today = today or date.today()
    if until < today:
        return 'expired'
    if until <= today + timedelta(days=CERTIFICATE_EXPIRING_DAYS):
        return 'expiring'
    return 'valid'


def age_on(birth_date: date | None, today: date | None = None) -> int | None:
    if not birth_date:
        return None
    today = today or date.today()
    return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))


def validate_new_password(password: Any) -> str | None:
    """Devuelve un mensaje de error o None si la contraseña es aceptable."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f'La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.'
    if len(password) > 128:
        return 'La contraseña es demasiado larga.'
    return None
