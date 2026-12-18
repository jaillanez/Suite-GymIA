"""Tarjeta de publicidad de CompraVendeAquí en la página de reservas.

Alma pide desde el servidor una tanda de productos al azar (sin datos de las alumnas) y la guarda unos minutos.
Acá se valida lo que llega: solo se muestran imágenes y links https de los dominios permitidos, para que un
error o un dato raro del otro sistema no pueda mandar a las alumnas a cualquier sitio.
"""
from __future__ import annotations

from urllib.parse import urlsplit

FEED_TTL_SECONDS = 600       # tanda de productos guardada 10 minutos
FEED_RETRY_SECONDS = 120     # si CompraVendeAquí no responde, se reintenta a los 2 minutos
FEED_TIMEOUT_SECONDS = 3
MAX_ITEMS = 30
DEFAULT_ALLOWED_HOSTS = ('compravendeaqui.com.ar', 'www.compravendeaqui.com.ar')


def allowed_url(value, hosts) -> bool:
    if not isinstance(value, str) or len(value) > 1000:
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return (parts.scheme == 'https' and not parts.username and not parts.password
            and parts.port in (None, 443) and (parts.hostname or '').lower() in hosts)


def _text(value, limit):
    text = ' '.join(str(value or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def parse_item(raw, hosts):
    """Un producto listo para mostrar, o None si le falta algo o trae links de otro sitio."""
    if not isinstance(raw, dict):
        return None
    title = _text(raw.get('title'), 80)
    image, click = raw.get('image_url'), raw.get('click_url')
    if not title or not allowed_url(image, hosts) or not allowed_url(click, hosts):
        return None
    try:
        price = float(raw['price']) if raw.get('price') is not None else None
    except (TypeError, ValueError):
        price = None
    currency = raw.get('currency') if raw.get('currency') in ('ARS', 'USD') else 'ARS'
    return {'id': _text(raw.get('id'), 64), 'title': title, 'description': _text(raw.get('description'), 140),
            'price': price if price is None or price >= 0 else None, 'currency': currency,
            'image_url': image, 'click_url': click}


def parse_feed(payload, hosts):
    items = payload.get('items') if isinstance(payload, dict) else None
    parsed = [parse_item(raw, hosts) for raw in (items or [])[:MAX_ITEMS]]
    return [item for item in parsed if item]
