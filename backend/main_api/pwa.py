"""Manifest de la app instalable de cada gimnasio (su página de reservas en el celular)."""
from __future__ import annotations

import re

from brand import BRAND_NAME

_HEX_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
DEFAULT_THEME_COLOR = '#1a5f66'
ICONS = [
    {'src': '/assets/icons/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
    {'src': '/assets/icons/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
    {'src': '/assets/icons/icon-maskable-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
]


def short_app_name(name: str, limit: int = 12) -> str:
    """Nombre bajo el ícono: el del gimnasio, recortado en una palabra si es largo."""
    name = ' '.join(name.split())
    if len(name) <= limit:
        return name
    cut = name[:limit].rsplit(' ', 1)[0]
    return cut if len(cut) >= 4 else name[:limit]


def build_web_manifest(gym_name: str | None, subdomain: str, theme_color: str | None) -> dict:
    name = ' '.join((gym_name or '').split()) or BRAND_NAME
    color = theme_color if theme_color and _HEX_COLOR_RE.match(theme_color) else DEFAULT_THEME_COLOR
    start = f'/{subdomain}'
    return {
        # El id distinto por gimnasio permite instalar más de uno en el mismo celular.
        'id': start,
        'name': name,
        'short_name': short_app_name(name),
        'description': f'Reservá tus clases en {name}',
        'lang': 'es-AR',
        'start_url': start,
        'scope': '/',
        'display': 'standalone',
        'orientation': 'portrait',
        'background_color': '#e6e6e6',
        'theme_color': color,
        'icons': ICONS,
    }
