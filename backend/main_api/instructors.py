"""Profesores del estudio: ficha con especialidades. Reglas puras.

Las clases guardan el profesor como texto (`class_sessions.instructor`). La ficha se une a sus clases por nombre,
sin distinguir mayúsculas ni espacios de más; así no hay que volver a cargar las clases que ya existen.
"""
from __future__ import annotations

NAME_MAX = 100
BIO_MAX = 240
SPECIALTY_MAX = 30
MAX_SPECIALTIES = 6
# Ideas para empezar; cada estudio puede escribir las suyas.
SUGGESTED_SPECIALTIES = (
    'Principiantes', 'Espalda y postura', 'Embarazadas', 'Rehabilitación', 'Adultos mayores',
    'Deportistas', 'Avanzado', 'Suelo pélvico',
)
# Nombres que no son un profesor de verdad: no se ofrece crearles ficha.
PLACEHOLDERS = {'', 'a confirmar', 'sin asignar', 'por confirmar', '-'}


def name_key(name) -> str:
    """Clave para unir ficha y clases: «  alicia  » y «Alicia» son la misma persona."""
    return ' '.join(str(name or '').split()).casefold()


def is_placeholder(name) -> bool:
    return name_key(name) in PLACEHOLDERS


def clean_specialties(raw) -> list[str]:
    """Especialidades sin repetir (sin importar mayúsculas), recortadas y como mucho seis."""
    if isinstance(raw, str):
        raw = raw.split(',')
    if not isinstance(raw, (list, tuple)):
        return []
    seen, result = set(), []
    for item in raw:
        text = ' '.join(str(item or '').split())[:SPECIALTY_MAX]
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            result.append(text[0].upper() + text[1:])
        if len(result) >= MAX_SPECIALTIES:
            break
    return result


def validate_instructor(data) -> tuple[dict, dict]:
    """(datos limpios, errores) de la ficha."""
    errors, clean = {}, {}
    name = ' '.join(str(data.get('name') or '').split())
    if not name:
        errors['name'] = 'Escribí el nombre del profesor'
    elif len(name) > NAME_MAX:
        errors['name'] = f'El nombre puede tener hasta {NAME_MAX} letras'
    elif is_placeholder(name):
        errors['name'] = 'Escribí el nombre real del profesor'
    clean['name'] = name
    bio = ' '.join(str(data.get('bio') or '').split())
    if len(bio) > BIO_MAX:
        errors['bio'] = f'La presentación puede tener hasta {BIO_MAX} letras'
    clean['bio'] = bio
    clean['specialties'] = clean_specialties(data.get('specialties'))
    return clean, errors
