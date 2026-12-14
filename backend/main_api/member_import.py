"""Importación de socios desde planillas (.xlsx / .csv).

Módulo sin dependencias de Flask ni de la base: lee la planilla, sugiere qué columna
corresponde a cada campo del socio y valida/normaliza cada fila. La deduplicación contra
la base y la persistencia quedan en la capa de endpoints (app.py).
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterator

MAX_IMPORT_ROWS = 5000
MAX_IMPORT_COLUMNS = 100
MAX_CELL_LENGTH = 2000
SUPPORTED_EXTENSIONS = ('.xlsx', '.csv')


class ImportFileError(ValueError):
    """El archivo no se puede leer como planilla de socios."""


@dataclass(frozen=True)
class ImportField:
    key: str
    label: str
    required: bool = False
    # Encabezados reconocidos automáticamente (ya normalizados con normalize_header).
    synonyms: tuple[str, ...] = ()


IMPORT_FIELDS: tuple[ImportField, ...] = (
    ImportField('name', 'Nombre', required=True, synonyms=(
        'nombre', 'nombres', 'nombre y apellido', 'apellido y nombre', 'nombre completo',
        'cliente', 'socio', 'alumno', 'nombre cliente', 'nombre del cliente',
    )),
    ImportField('last_name', 'Apellido', synonyms=('apellido', 'apellidos')),
    ImportField('dni', 'DNI / Documento', synonyms=(
        'dni', 'documento', 'nro documento', 'n documento', 'numero documento',
        'numero de documento', 'nro de documento', 'doc', 'nro doc', 'cuit', 'cuil',
    )),
    ImportField('email', 'Email', synonyms=('email', 'e mail', 'mail', 'correo', 'correo electronico')),
    ImportField('phone', 'Teléfono', synonyms=(
        'telefono', 'tel', 'celular', 'movil', 'whatsapp', 'telefono celular', 'nro telefono',
    )),
    ImportField('birth_date', 'Fecha de nacimiento', synonyms=(
        'fecha de nacimiento', 'fecha nacimiento', 'nacimiento', 'fecha nac', 'f nacimiento', 'cumpleanos',
    )),
    ImportField('plan', 'Abono / Plan', synonyms=('abono', 'plan', 'membresia', 'tipo de abono', 'tipo abono')),
    ImportField('plan_end_date', 'Vencimiento del abono', synonyms=(
        'vencimiento', 'vence', 'fecha de vencimiento', 'vencimiento abono', 'vto', 'vto abono',
        'fecha vencimiento', 'vencimiento del abono',
    )),
    ImportField('membership_start', 'Fecha de alta', synonyms=(
        'fecha de alta', 'alta', 'fecha alta', 'fecha de ingreso', 'ingreso', 'inicio', 'socio desde',
    )),
    ImportField('medical_certificate_until', 'Vencimiento certificado médico', synonyms=(
        'certificado', 'certificado medico', 'apto medico', 'vencimiento certificado',
        'vto certificado', 'vencimiento apto medico', 'vencimiento certificado medico',
    )),
    ImportField('branch', 'Sucursal', synonyms=('sucursal', 'sede', 'local', 'sucursal asignada')),
    ImportField('notes', 'Notas', synonyms=('notas', 'nota', 'observaciones', 'observacion', 'comentarios')),
)
FIELDS_BY_KEY = {f.key: f for f in IMPORT_FIELDS}
DATE_FIELDS = ('birth_date', 'plan_end_date', 'membership_start', 'medical_certificate_until')

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_DNI_RE = re.compile(r'^[A-Za-z0-9]{5,15}$')
_EXCEL_EPOCH = date(1899, 12, 30)


def normalize_header(value: Any) -> str:
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^a-z0-9]+', ' ', text.lower())
    return re.sub(r'\s+', ' ', text).strip()


# ---------------------------------------------------------------------------
# Lectura de archivos
# ---------------------------------------------------------------------------

def read_table(filename: str, content: bytes) -> tuple[list[str], list[list[Any]]]:
    """Devuelve (encabezados, filas). La primera fila no vacía se toma como encabezado."""
    name = (filename or '').lower()
    if name.endswith('.xlsx'):
        raw_rows = _read_xlsx(content)
    elif name.endswith('.csv'):
        raw_rows = _read_csv(content)
    elif name.endswith('.xls'):
        raise ImportFileError('El formato .xls (Excel 97-2003) no está soportado: abrilo en Excel y guardalo como .xlsx.')
    else:
        raise ImportFileError('Formato no soportado. Subí un archivo .xlsx o .csv.')

    rows: list[list[Any]] = []
    for raw in raw_rows:
        row = list(raw)[:MAX_IMPORT_COLUMNS]
        if not any(_cell_text(c) for c in row):
            continue
        rows.append([_bounded_cell(c) for c in row])
        if len(rows) > MAX_IMPORT_ROWS + 1:  # +1 por el encabezado
            raise ImportFileError(f'La planilla tiene más de {MAX_IMPORT_ROWS} filas; el máximo por importación es {MAX_IMPORT_ROWS}.')
    if not rows:
        raise ImportFileError('La planilla está vacía.')

    headers = [_cell_text(c) for c in rows[0]]
    # Columnas vacías al final del encabezado (p. ej. relleno de max_col) no se pueden mapear.
    while headers and not headers[-1]:
        headers.pop()
    data_rows = rows[1:]
    if not data_rows:
        raise ImportFileError('La planilla tiene encabezados pero ninguna fila de socios.')

    width = len(headers)
    normalized = [(r + [None] * width)[:width] for r in data_rows]
    return headers, normalized


def _bounded_cell(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_CELL_LENGTH:
        return value[:MAX_CELL_LENGTH]
    return value


def _read_xlsx(content: bytes) -> Iterator[tuple[Any, ...]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - dependencia declarada en requirements.txt
        raise ImportFileError('El servidor no tiene soporte para .xlsx (falta openpyxl).') from exc
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ImportFileError('No se pudo leer el archivo .xlsx. Verificá que no esté dañado ni protegido con contraseña.') from exc
    try:
        sheet = workbook.worksheets[0]
        yield from sheet.iter_rows(values_only=True, max_col=MAX_IMPORT_COLUMNS)
    finally:
        workbook.close()


def _read_csv(content: bytes) -> Iterator[list[str]]:
    for encoding in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - latin-1 decodifica cualquier byte
        raise ImportFileError('No se pudo leer el archivo CSV.')
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=';,\t')
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ';' if sample.count(';') > sample.count(',') else ','
    return csv.reader(io.StringIO(text), delimiter=delimiter)


def preview_cell_text(value: Any) -> str | None:
    """Texto de una celda para mostrar en la vista previa (fechas sin hora de medianoche)."""
    if value is None:
        return None
    if isinstance(value, datetime) and value.time() == datetime.min.time():
        return value.strftime('%d/%m/%Y')
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.strftime('%d/%m/%Y')
    return _cell_text(value)


def _cell_text(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


# ---------------------------------------------------------------------------
# Mapeo de columnas
# ---------------------------------------------------------------------------

def suggest_mapping(headers: list[str]) -> dict[str, int | None]:
    """Sugiere el índice de columna para cada campo según el encabezado."""
    normalized = [normalize_header(h) for h in headers]
    mapping: dict[str, int | None] = {}
    used: set[int] = set()
    for import_field in IMPORT_FIELDS:
        mapping[import_field.key] = None
        for idx, header in enumerate(normalized):
            if idx not in used and header in import_field.synonyms:
                mapping[import_field.key] = idx
                used.add(idx)
                break
    return mapping


def validate_mapping(mapping: dict[str, Any], column_count: int) -> dict[str, int | None]:
    clean: dict[str, int | None] = {}
    seen: dict[int, str] = {}
    for key in FIELDS_BY_KEY:
        raw = mapping.get(key)
        if raw in (None, '', -1, '-1'):
            clean[key] = None
            continue
        try:
            idx = int(raw)
        except (TypeError, ValueError) as exc:
            raise ImportFileError(f'Columna inválida para {FIELDS_BY_KEY[key].label}.') from exc
        if not 0 <= idx < column_count:
            raise ImportFileError(f'Columna fuera de rango para {FIELDS_BY_KEY[key].label}.')
        if idx in seen:
            raise ImportFileError(
                f'La misma columna está asignada a {FIELDS_BY_KEY[seen[idx]].label} y {FIELDS_BY_KEY[key].label}.')
        seen[idx] = key
        clean[key] = idx
    for import_field in IMPORT_FIELDS:
        if import_field.required and clean.get(import_field.key) is None:
            raise ImportFileError(f'Asigná una columna para "{import_field.label}".')
    return clean


# ---------------------------------------------------------------------------
# Normalización y validación de filas
# ---------------------------------------------------------------------------

@dataclass
class MemberRow:
    row_number: int  # número de fila en la planilla (1 = encabezado)
    data: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def parse_date(value: Any) -> date | None:
    """Acepta fechas de Excel (datetime o número de serie) y texto dd/mm/aaaa, dd-mm-aa o aaaa-mm-dd."""
    if value is None or value == '':
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 1 <= value < 100000:
            return _EXCEL_EPOCH + timedelta(days=int(value))
        raise ValueError('fecha inválida')
    text = str(value).strip()
    if not text:
        return None
    text = text.split(' ')[0].split('T')[0]
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%Y-%m-%d', '%Y/%m/%d', '%d/%m/%y', '%d-%m-%y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError('fecha inválida')


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value or ''))


def is_valid_dni(value: str) -> bool:
    return bool(_DNI_RE.match(value or ''))


def normalize_dni(value: Any) -> str | None:
    text = _cell_text(value)
    if not text:
        return None
    return re.sub(r'[\s.\-]', '', text).upper()


def build_member_rows(rows: list[list[Any]], mapping: dict[str, int | None], today: date | None = None) -> list[MemberRow]:
    """Normaliza y valida cada fila. Marca duplicados dentro del mismo archivo."""
    today = today or date.today()
    results: list[MemberRow] = []
    seen_dni: dict[str, int] = {}
    seen_email: dict[str, int] = {}

    for offset, raw in enumerate(rows):
        member = MemberRow(row_number=offset + 2)

        def cell(key: str) -> Any:
            idx = mapping.get(key)
            return raw[idx] if idx is not None and idx < len(raw) else None

        name = _cell_text(cell('name'))
        last_name = _cell_text(cell('last_name'))
        if name and not last_name and mapping.get('last_name') is None and ',' in name:
            # "Pérez, Juan" → apellido "Pérez", nombre "Juan"
            last_part, first_part = [p.strip() for p in name.split(',', 1)]
            if last_part and first_part:
                name, last_name = first_part, last_part
        if not name:
            member.errors.append('Falta el nombre.')
        member.data['name'] = name[:100]
        member.data['last_name'] = last_name[:100] or None

        dni = normalize_dni(cell('dni'))
        if dni and not _DNI_RE.match(dni):
            member.errors.append(f'DNI inválido: "{_cell_text(cell("dni"))}".')
            dni = None
        member.data['dni'] = dni

        email = _cell_text(cell('email')).lower()
        if email and not _EMAIL_RE.match(email):
            member.warnings.append(f'Email inválido ("{email}"): se importa sin email.')
            email = ''
        member.data['email'] = email[:120] or None

        phone = _cell_text(cell('phone'))
        member.data['phone'] = phone[:50] or None

        for key in DATE_FIELDS:
            try:
                member.data[key] = parse_date(cell(key))
            except ValueError:
                member.data[key] = None
                member.warnings.append(
                    f'{FIELDS_BY_KEY[key].label}: "{_cell_text(cell(key))}" no es una fecha válida, se deja vacía.')
        birth = member.data.get('birth_date')
        if birth and (birth > today or birth.year < 1900):
            member.warnings.append('Fecha de nacimiento fuera de rango, se deja vacía.')
            member.data['birth_date'] = None

        plan = _cell_text(cell('plan'))
        member.data['plan'] = plan[:50] or None
        end_date = member.data.get('plan_end_date')
        member.data['plan_status'] = 'inactive' if end_date and end_date < today else 'active'

        member.data['branch'] = _cell_text(cell('branch'))[:60] or None

        notes = _cell_text(cell('notes'))
        member.data['notes'] = notes[:2000] or None

        if not dni and not member.data['email'] and member.is_valid:
            member.warnings.append('Sin DNI ni email: no se podrá detectar si se importa dos veces.')

        if dni:
            if dni in seen_dni:
                member.errors.append(f'DNI repetido en la planilla (fila {seen_dni[dni]}).')
            else:
                seen_dni[dni] = member.row_number
        if member.data['email']:
            if member.data['email'] in seen_email:
                member.errors.append(f'Email repetido en la planilla (fila {seen_email[member.data["email"]]}).')
            else:
                seen_email[member.data['email']] = member.row_number

        results.append(member)
    return results


def fields_spec() -> list[dict[str, Any]]:
    return [{'key': f.key, 'label': f.label, 'required': f.required} for f in IMPORT_FIELDS]
