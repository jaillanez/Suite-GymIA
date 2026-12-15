"""Genera docker/nginx/nginx.https.conf a partir de docker/nginx/nginx.conf para un dominio.

Las rutas quedan en un solo lugar (nginx.conf): esto solo cambia el puerto 80 por 443 con el certificado
de Let's Encrypt y agrega un servidor en el 80 que redirige a https y responde el desafío de certbot.
Uso: python3 nginx_https_conf.py <dominio> <nginx.conf> <salida>
"""
import re
import sys

DOMAIN_RE = re.compile(r'^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$')
PLAIN = '        listen 80;\n        server_name localhost;\n'


def build(domain: str, source: str) -> str:
    if not DOMAIN_RE.match(domain):
        raise ValueError(f'Dominio inválido: {domain}')
    if source.count(PLAIN) != 1 or source.count('    server {\n') != 1:
        raise ValueError('nginx.conf cambió de forma: revisá este script antes de generar la versión https')
    tls = (
        '        listen 443 ssl;\n'
        '        http2 on;\n'
        f'        server_name {domain};\n'
        f'        ssl_certificate /etc/letsencrypt/live/{domain}/fullchain.pem;\n'
        f'        ssl_certificate_key /etc/letsencrypt/live/{domain}/privkey.pem;\n'
        '        ssl_protocols TLSv1.2 TLSv1.3;\n'
        '        ssl_session_cache shared:SSL:10m;\n'
        '        add_header Strict-Transport-Security "max-age=31536000" always;\n'
    )
    redirect = (
        '    server {\n'
        '        listen 80;\n'
        f'        server_name {domain};\n'
        '        location /.well-known/acme-challenge/ {\n'
        '            root /var/www/certbot;\n'
        '        }\n'
        '        location / {\n'
        '            return 301 https://$host$request_uri;\n'
        '        }\n'
        '    }\n\n'
    )
    return source.replace(PLAIN, tls).replace('    server {\n', redirect + '    server {\n', 1)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    domain = sys.argv[1].strip().lower()
    with open(sys.argv[2], encoding='utf-8') as handle:
        result = build(domain, handle.read())
    with open(sys.argv[3], 'w', encoding='utf-8') as handle:
        handle.write(result)
    print(f'Generado {sys.argv[3]} para {domain}')
