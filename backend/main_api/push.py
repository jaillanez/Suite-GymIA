"""Notificaciones de la app instalada (Web Push): gratis, sin WhatsApp ni servicios pagos.

Las claves VAPID identifican al servidor ante Google, Apple y Mozilla. Se crean una vez: salen de
VAPID_PUBLIC_KEY/VAPID_PRIVATE_KEY si están en el entorno, o las genera la app y las guarda en la base.
"""
import base64
import json
import logging
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

logger = logging.getLogger('gymia.push')

# Respuestas del servicio de push que significan «esta suscripción ya no existe»: se borra.
GONE_STATUSES = (404, 410)

# Solo se envía a los servicios de push de los navegadores: una suscripción no puede apuntar a otro servidor.
PUSH_HOSTS = ('fcm.googleapis.com', 'updates.push.services.mozilla.com')
PUSH_HOST_SUFFIXES = ('.push.apple.com', '.notify.windows.com', '.push.services.mozilla.com')


def is_allowed_endpoint(endpoint) -> bool:
    try:
        parsed = urlparse(str(endpoint or ''))
        port = parsed.port
    except ValueError:
        return False
    host = (parsed.hostname or '').rstrip('.').lower()
    if parsed.scheme != 'https' or not host or parsed.username or parsed.password or port not in (None, 443):
        return False
    return host in PUSH_HOSTS or any(host.endswith(suffix) for suffix in PUSH_HOST_SUFFIXES)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def generate_vapid_keys():
    """(pública, privada) en base64url: la pública va al navegador, la privada firma cada envío."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, 'big')
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return _b64url(public), _b64url(private)


def build_payload(message, url=None, tag=None):
    """Lo que recibe el service worker: título, texto, a dónde ir al tocarla y una etiqueta para no apilar."""
    return json.dumps({'title': message['title'], 'body': message['body'], 'url': url or '/', 'tag': tag},
                      ensure_ascii=False)


def send(subscription, payload, private_key, subject, ttl=3600):
    """Envía una notificación. Devuelve el código HTTP del servicio de push (o 0 si no hubo respuesta)."""
    import requests
    from pywebpush import WebPushException, webpush

    if not is_allowed_endpoint(subscription.get('endpoint')):
        logger.warning('Suscripción con un destino no permitido: no se envía')
        return 404  # Se trata como inexistente: la suscripción se borra.
    session = requests.Session()
    session.max_redirects = 0  # Sin redirecciones: el pedido no puede terminar en otro servidor.
    try:
        response = webpush(
            subscription_info={'endpoint': subscription['endpoint'],
                               'keys': {'p256dh': subscription['p256dh'], 'auth': subscription['auth']}},
            data=payload,
            vapid_private_key=private_key,
            vapid_claims={'sub': subject},
            ttl=ttl,
            timeout=8,
            requests_session=session,
        )
        return getattr(response, 'status_code', 201)
    except WebPushException as error:
        status = getattr(error.response, 'status_code', 0) if error.response is not None else 0
        if status not in GONE_STATUSES:
            logger.warning('Push rechazado (%s)', status)
        return status
    except Exception:  # Red caída o servicio lento: se pierde ese aviso, no la operación.
        logger.exception('Falló el envío de una notificación')
        return 0
