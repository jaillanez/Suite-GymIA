"""Ingreso con huella, cara, patrón o PIN del celular (llaves de acceso / WebAuthn).

Reglas puras: a qué sitio quedan atadas las llaves, qué nombre mostrar para cada celular y cómo validar lo que
manda el navegador. La verificación criptográfica la hace la librería `webauthn`.
"""
from __future__ import annotations

import re
from datetime import timedelta

# Lo que dura un pedido de huella: alcanza para apoyar el dedo, no para reutilizarlo después.
CHALLENGE_TTL = timedelta(minutes=5)
# Llaves por cuenta: un celular, una tablet, una compu y alguno que se cambió.
MAX_PASSKEYS_PER_USER = 10
# Llaves que el navegador recuerda y manda al pedir la huella (sin datos de la persona).
MAX_REMEMBERED_IDS = 5
# Desafíos abiertos por conexión (duran 5 minutos): más que esto es alguien pidiendo sin parar.
MAX_OPEN_CHALLENGES_PER_IP = 30

_LOCAL_HOSTS = ('localhost', '127.0.0.1')
_CREDENTIAL_ID_RE = re.compile(r'^[A-Za-z0-9_-]{16,1400}$')


def relying_party(host: str | None, configured_rp_id: str | None = None,
                  configured_origins: str | None = None) -> tuple[str, list[str]]:
    """(dominio al que quedan atadas las llaves, orígenes válidos).

    Con WEBAUTHN_RP_ID configurado se usa ese dominio; si no, el del pedido. Solo en la compu de desarrollo
    (localhost) se acepta http, porque los navegadores permiten llaves ahí sin https.
    """
    host = (host or '').strip().lower()
    hostname = host.split(':')[0]
    if configured_rp_id:
        rp_id = configured_rp_id.strip().lower()
        origins = [o.strip().rstrip('/') for o in (configured_origins or '').split(',') if o.strip()]
        return rp_id, origins or [f'https://{rp_id}']
    origins = [f'https://{host}']
    if hostname in _LOCAL_HOSTS:
        origins.append(f'http://{host}')
    return hostname, origins


def valid_credential_id(value) -> bool:
    return isinstance(value, str) and bool(_CREDENTIAL_ID_RE.match(value))


def remembered_ids(raw) -> list[str]:
    """Ids de llaves que manda el navegador: solo los que tienen forma válida y sin repetir."""
    if not isinstance(raw, list):
        return []
    seen = []
    for value in raw:
        if valid_credential_id(value) and value not in seen:
            seen.append(value)
        if len(seen) >= MAX_REMEMBERED_IDS:
            break
    return seen


def device_label(user_agent: str | None) -> str:
    """Nombre corto del celular o la compu donde se activó la huella, para reconocerla en la lista."""
    ua = (user_agent or '').lower()
    if 'iphone' in ua:
        return 'iPhone'
    if 'ipad' in ua:
        return 'iPad'
    if 'android' in ua:
        return 'Celular Android'
    if 'macintosh' in ua or 'mac os' in ua:
        return 'Mac'
    if 'windows' in ua:
        return 'Compu Windows'
    return 'Este dispositivo'
