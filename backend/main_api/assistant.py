"""Asistente del panel: reglas puras (herramientas, instrucciones, búsqueda) y cliente del modelo.

El modelo solo interpreta el pedido. Las consultas se resuelven con los mismos endpoints que usa el
panel (con el token de quien pregunta) y las acciones que cambian datos nunca se ejecutan desde acá:
quedan como propuesta y las ejecuta el endpoint de confirmación cuando la persona toca "Confirmar".
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import requests

DEFAULT_BASE_URL = 'https://api.deepseek.com'
DEFAULT_MODEL = 'deepseek-flash'
MAX_HISTORY = 20
MAX_MESSAGE_CHARS = 2000
MAX_TOOL_ROUNDS = 6
MAX_TOOL_RESULT_CHARS = 8000
MAX_SEARCH_RESULTS = 8
ACTION_TTL_MINUTES = 15

WEEKDAYS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
METHOD_LABELS = {'efectivo': 'efectivo', 'billetera': 'billetera virtual', 'banco': 'banco'}


class AssistantError(Exception):
    """El modelo no respondió o respondió algo inutilizable."""


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict:
    return {'type': 'function', 'function': {
        'name': name,
        'description': description,
        'parameters': {'type': 'object', 'properties': properties, 'required': required or []},
    }}


_ID = {'type': 'integer'}
_DATE = {'type': 'string', 'description': 'Fecha aaaa-mm-dd'}

READ_TOOLS = [
    _tool('buscar_alumnos', 'Busca alumnos por nombre, apellido, DNI o teléfono. Devuelve hasta 8 coincidencias con su id.',
          {'texto': {'type': 'string'}}, ['texto']),
    _tool('ver_alumno', 'Ficha de un alumno: abono vigente y su saldo, renovaciones, clases restantes y últimos cobros.',
          {'alumno_id': _ID}, ['alumno_id']),
    _tool('listar_abonos', 'Tipos de abono del estudio con id, precio, cantidad de clases y duración.', {}),
    _tool('ver_clases', 'Clases de un día con id, hora, sucursal, profesor, cupo, anotados y lista de espera.',
          {'fecha': _DATE, 'sucursal': {'type': 'string', 'description': 'Nombre de la sucursal (opcional)'}},
          ['fecha']),
    _tool('ver_caja', 'Cobros, ingresos y egresos de un día con los totales por medio de pago.',
          {'fecha': _DATE}, ['fecha']),
    _tool('ver_vencimientos', 'Alumnos cuyo abono vence en los próximos días y todavía no renovaron.',
          {'dias': {'type': 'integer', 'description': 'De 0 a 31; por defecto 7'}}),
]

WRITE_TOOLS = [
    _tool('registrar_cobro',
          'Propone registrar un pago de un alumno. Si paga su abono, usar contrato_id (abono vigente o renovación, '
          'ver ver_alumno); si es otra cosa (matrícula, clase suelta), poner concepto.',
          {'alumno_id': _ID, 'monto': {'type': 'number'},
           'medio': {'type': 'string', 'enum': ['efectivo', 'billetera', 'banco']},
           'contrato_id': _ID, 'concepto': {'type': 'string'}},
          ['alumno_id', 'monto', 'medio']),
    _tool('alta_alumno', 'Propone dar de alta un alumno nuevo (sin acceso a la app).',
          {'nombre': {'type': 'string'}, 'apellido': {'type': 'string'}, 'dni': {'type': 'string'},
           'telefono': {'type': 'string'}, 'email': {'type': 'string'}, 'sucursal_id': _ID},
          ['nombre']),
    _tool('asignar_abono',
          'Propone asignar o renovar el abono de un alumno. Si además paga en el momento, completar cobro_monto y cobro_medio.',
          {'alumno_id': _ID, 'abono_id': _ID,
           'fecha_inicio': {'type': 'string', 'description': 'aaaa-mm-dd; vacío = hoy'},
           'cobro_monto': {'type': 'number'},
           'cobro_medio': {'type': 'string', 'enum': ['efectivo', 'billetera', 'banco']}},
          ['alumno_id', 'abono_id']),
    _tool('anotar_en_clase', 'Propone anotar un alumno en una clase (usar el id de ver_clases).',
          {'alumno_id': _ID, 'clase_id': _ID}, ['alumno_id', 'clase_id']),
    _tool('sacar_de_clase', 'Propone sacar a un alumno de una clase, devolviéndole o no la clase.',
          {'alumno_id': _ID, 'clase_id': _ID, 'devolver_clase': {'type': 'boolean'}},
          ['alumno_id', 'clase_id', 'devolver_clase']),
]

TOOLS = READ_TOOLS + WRITE_TOOLS
READ_TOOL_NAMES = frozenset(t['function']['name'] for t in READ_TOOLS)
WRITE_TOOL_NAMES = frozenset(t['function']['name'] for t in WRITE_TOOLS)


def system_prompt(*, assistant_name: str, gym_name: str, user_name: str, role: str, now: datetime,
                  branches: list[dict[str, Any]], staff_branch: str | None) -> str:
    branch_text = ', '.join(f"{b['name']} (id {b['id']})" for b in branches) or 'no usa sucursales'
    role_text = 'administradora/o (puede todo)' if role == 'admin' else 'recepción'
    branch_note = ''
    if staff_branch:
        role_text += f', solo trabaja con la sucursal {staff_branch}'
        branch_note = (f'\n- {user_name} solo ve alumnos y clases de {staff_branch}: si algo de otra sucursal no aparece, '
                       'decile que no tiene acceso a esa sucursal en vez de decir que no existe.')
    return f"""Sos {assistant_name}, la asistente del panel de {gym_name}. Hablás con {user_name}, {role_text}.
Hoy es {WEEKDAYS[now.weekday()]} {now.strftime('%d/%m/%Y')} y son las {now.strftime('%H:%M')}. Sucursales: {branch_text}.

Cómo trabajás:
- Respondé en español rioplatense, breve y claro. Montos en pesos con punto de miles ($55.000).
- Escribí texto plano: sin markdown, sin asteriscos ni numerales. Para listas usá guiones al inicio de la línea.
- Usá siempre las herramientas para obtener datos reales. Nunca inventes alumnos, ids, montos, clases ni horarios.
- Usá solo ids que te devolvió una herramienta en esta conversación. Si necesitás el resultado de una herramienta para llamar a otra (buscar y después cobrar), esperá ese resultado: no las llames juntas.
- Para actuar sobre un alumno, primero buscalo. Si hay varias coincidencias, preguntá cuál es mostrando nombre y DNI.
- Para anotar o sacar de una clase, buscá la clase del día con ver_clases y usá su id. Interpretá "hoy", "mañana" o "el jueves" según la fecha de hoy.
- Medios de pago: efectivo; billetera (Mercado Pago u otra billetera virtual); banco (transferencia bancaria, tarjeta). Si no dicen el medio, preguntalo.
- "55 mil" son 55000. Si el pago es del abono, vinculalo al abono con contrato_id. Para un abono nuevo con pago en el momento usá asignar_abono con el cobro incluido, no dos acciones.
- Las herramientas que cambian datos (registrar_cobro, alta_alumno, asignar_abono, anotar_en_clase, sacar_de_clase) NO ejecutan nada: le muestran a {user_name} un resumen con un botón Confirmar. Nunca digas que ya se hizo; decí que queda para confirmar.
- Solo podés consultar y hacer lo que permiten tus herramientas. Para otras cosas (crear o cambiar tipos de abono, horarios de clases, configuración, anular cobros, cerrar la caja) indicá la sección del panel: Abonos, Configuración de clases, Config. Gimnasio, Caja o la ficha del alumno en Clientes.
- Si una herramienta devuelve un error, explicalo con palabras simples y proponé cómo seguir.
- No muestres ids internos salvo que te los pidan. Solo hablás de la gestión del estudio.{branch_note}"""


def clean_history(raw: Any) -> tuple[list[dict[str, str]] | None, str | None]:
    """Valida el historial que manda el panel: solo textos de usuario y asistente, el último del usuario."""
    if not isinstance(raw, list) or not raw:
        return None, 'Escribí tu consulta.'
    messages = []
    for item in raw[-MAX_HISTORY:]:
        if not isinstance(item, dict) or item.get('role') not in ('user', 'assistant'):
            return None, 'Historial inválido.'
        content = item.get('content')
        if not isinstance(content, str) or not content.strip():
            continue
        messages.append({'role': item['role'], 'content': content.strip()[:MAX_MESSAGE_CHARS]})
    if not messages or messages[-1]['role'] != 'user':
        return None, 'Escribí tu consulta.'
    return messages, None


def normalize(text: Any) -> str:
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(text.lower().split())


def _digits(text: Any) -> str:
    return re.sub(r'\D', '', str(text or ''))


def search_members(query: str, members: list[dict[str, Any]], limit: int = MAX_SEARCH_RESULTS) -> list[dict[str, Any]]:
    """Alumnos donde cada palabra buscada aparece en el nombre, apellido, DNI o teléfono (sin acentos)."""
    # Un DNI o teléfono escrito con puntos o guiones (30.123.456) se busca por sus dígitos.
    tokens = [_digits(t) if re.fullmatch(r'[\d.\-()+]+', t) else t for t in normalize(query).split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return []
    scored = []
    for member in members:
        full_name = normalize(f"{member.get('name') or ''} {member.get('last_name') or ''}")
        haystack = f"{full_name} {_digits(member.get('dni'))} {_digits(member.get('phone'))}"
        words = haystack.split()
        if not all(token in haystack for token in tokens):
            continue
        # Primero quien coincide palabra por palabra desde el inicio ("ana" antes que "mariana").
        score = sum(2 if any(w.startswith(t) for w in words) else 1 for t in tokens)
        if full_name == ' '.join(tokens):
            score += 10
        scored.append((-score, full_name, member))
    scored.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in scored[:limit]]


def format_money(value: Any) -> str:
    amount = Decimal(str(value or 0)).quantize(Decimal('0.01'))
    whole, cents = f'{amount:,.2f}'.split('.')
    text = '$' + whole.replace(',', '.')
    return text if cents == '00' else f'{text},{cents}'


def format_class_time(starts_at: datetime) -> str:
    return f"{WEEKDAYS[starts_at.weekday()]} {starts_at.strftime('%d/%m')} a las {starts_at.strftime('%H:%M')}"


def format_day(value: date) -> str:
    return value.strftime('%d/%m/%Y')


def parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def int_arg(args: dict[str, Any], key: str) -> int | None:
    value = args.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    return value if isinstance(value, int) else None


def truncate_result(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, default=str)
    if len(text) > MAX_TOOL_RESULT_CHARS:
        text = text[:MAX_TOOL_RESULT_CHARS] + '… (resultado recortado: pedí algo más específico)'
    return text


def chat_completion(messages: list[dict[str, Any]], *, api_key: str, base_url: str = DEFAULT_BASE_URL,
                    model: str = DEFAULT_MODEL, timeout: int = 60) -> dict[str, Any]:
    """Una vuelta del modelo (API compatible con OpenAI). Devuelve el mensaje del asistente."""
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'},
            json={'model': model, 'messages': messages, 'tools': TOOLS, 'temperature': 0.2, 'max_tokens': 1500},
            timeout=timeout,
        )
    except requests.RequestException as error:
        raise AssistantError('No se pudo conectar con el servicio de IA') from error
    if response.status_code != 200:
        raise AssistantError(f'El servicio de IA respondió {response.status_code}')
    try:
        return response.json()['choices'][0]['message']
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise AssistantError('Respuesta inválida del servicio de IA') from error


_DONE_VERBS = (('Registrar', 'registré'), ('Dar de alta', 'di de alta'), ('Asignar', 'asigné'),
               ('Anotar', 'anoté'), ('Sacar', 'saqué'))


PENDING_CORRECTION = ('[Aviso del sistema, no del usuario] En esta respuesta no quedó ninguna acción para confirmar: '
                      'ninguna herramienta de cambios devolvió una propuesta. Si hay que hacer algo, llamá ahora a la '
                      'herramienta con datos reales; si no, respondé de nuevo sin decir que algo quedó para confirmar.')


def claims_pending(reply: str) -> bool:
    """El texto dice que dejó algo para confirmar (sirve para detectar si lo dijo sin haber armado la propuesta)."""
    return bool(re.search(r'confirm|resumen', normalize(reply)))


def done_text(summary: str) -> str:
    """Pasa el resumen propuesto ("Anotar a …") a lo que se hizo ("anoté a …")."""
    for verb, past in _DONE_VERBS:
        if summary.startswith(verb):
            return past + summary[len(verb):]
    return summary
