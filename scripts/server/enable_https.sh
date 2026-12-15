#!/usr/bin/env bash
# Activa HTTPS con Let's Encrypt en el servidor (hace falta para instalar la app en el celular).
#
# Antes: el dominio tiene que apuntar (registro A) a la IP del servidor y los puertos 80 y 443 tienen
# que estar abiertos. Se corre en el servidor, desde la raíz del repo:
#   scripts/server/enable_https.sh app.tudominio.com tu@email.com
# Se puede volver a correr: si el certificado ya existe, solo regenera la configuración y reinicia nginx.
set -euo pipefail

DOMAIN="${1:-}"
EMAIL="${2:-}"
if [ -z "$DOMAIN" ] || [ -z "$EMAIL" ]; then
  echo "Uso: $0 <dominio> <email para avisos de Let's Encrypt>" >&2
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DOCKER_DIR="$ROOT/docker"
COMPOSE="docker compose"
if ! docker compose version >/dev/null 2>&1; then COMPOSE="docker-compose"; fi
COMPOSE_FILES="-f $DOCKER_DIR/docker-compose.yml -f $DOCKER_DIR/docker-compose.https.yml"

mkdir -p "$DOCKER_DIR/certbot/conf" "$DOCKER_DIR/certbot/www"

python3 "$ROOT/scripts/server/nginx_https_conf.py" "$DOMAIN" \
  "$DOCKER_DIR/nginx/nginx.conf" "$DOCKER_DIR/nginx/nginx.https.conf"

if [ ! -f "$DOCKER_DIR/certbot/conf/live/$DOMAIN/fullchain.pem" ]; then
  echo "Pidiendo el certificado para $DOMAIN (certbot usa el puerto 80 un momento)..."
  # Si nginx ya ocupa el 80 (por una corrida anterior), se lo frena mientras certbot valida el dominio.
  $COMPOSE $COMPOSE_FILES stop nginx >/dev/null 2>&1 || true
  docker run --rm -p 80:80 \
    -v "$DOCKER_DIR/certbot/conf:/etc/letsencrypt" \
    certbot/certbot certonly --standalone --non-interactive --agree-tos \
    --email "$EMAIL" -d "$DOMAIN"
fi

echo "Validando la configuración de nginx..."
$COMPOSE $COMPOSE_FILES run --rm --no-deps --entrypoint nginx nginx -t

$COMPOSE $COMPOSE_FILES up -d nginx certbot
echo "Listo: https://$DOMAIN (el certificado se renueva solo)."
