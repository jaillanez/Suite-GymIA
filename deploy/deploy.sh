#!/usr/bin/env bash
# Deploy de la Suite GymIA en el servidor: git pull -> build -> esquema -> levantar.
# El esquema se actualiza en el servicio `migrate` antes de la API; si falla, la API vieja sigue
# andando. No borra volúmenes ni datos.
set -euo pipefail
cd /opt/suite-gymia
COMPOSE="docker compose --env-file deploy/.env.server -f deploy/compose.server.yml"

[[ -f deploy/.env.server ]] || { echo "Falta deploy/.env.server: correr ./deploy/generar-claves.sh"; exit 1; }
valor() { grep -E "^$1=" deploy/.env.server | tail -1 | cut -d= -f2- || true; }
for clave in DB_PASSWORD SECRET_KEY JWT_SECRET_KEY; do
  [[ -n "$(valor $clave)" ]] || { echo "Falta $clave en deploy/.env.server: correr ./deploy/generar-claves.sh"; exit 1; }
done
EDGE=$(valor EDGE_NETWORK); EDGE=${EDGE:-suite-turnos_edge}
PUERTO=$(valor WEB_BIND_PORT); PUERTO=${PUERTO:-8690}
EDGE_SUBNET=$(docker network inspect "$EDGE" -f '{{(index .IPAM.Config 0).Subnet}}' 2>/dev/null) \
  || { echo "No existe la red del Caddy compartido ($EDGE)."; exit 1; }
export EDGE_SUBNET
# Se guarda en .env.server para que los comandos manuales (create-admin) también lo tengan.
if grep -q "^EDGE_SUBNET=" deploy/.env.server; then
  sed -i "s|^EDGE_SUBNET=.*|EDGE_SUBNET=$EDGE_SUBNET|" deploy/.env.server
else
  echo "EDGE_SUBNET=$EDGE_SUBNET" >> deploy/.env.server
fi
# El puerto local no tiene que estar tomado por otro proyecto del servidor.
if ss -ltn "sport = :$PUERTO" | grep -q LISTEN && ! docker ps --format '{{.Names}} {{.Ports}}' | grep -q "^suite-gymia-web .*:$PUERTO->"; then
  echo "El puerto $PUERTO ya lo usa otro servicio: cambiá WEB_BIND_PORT en deploy/.env.server."; exit 1
fi

echo "== 1/5  git pull =="
git pull --ff-only

echo "== 2/5  build =="
$COMPOSE build migrate

echo "== 3/5  esquema de la base =="
$COMPOSE up -d postgres
$COMPOSE run --rm migrate

echo "== 4/5  levantar api, avisos y web =="
$COMPOSE up -d --no-deps --wait api
$COMPOSE up -d --no-deps notifier
# Se recrea para que tome cambios de la plantilla de nginx.
$COMPOSE up -d --no-deps --force-recreate web

echo "== 5/5  estado =="
$COMPOSE ps
codigo=000
for _ in $(seq 1 15); do
  codigo=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PUERTO/" || true)
  [[ "$codigo" == 200 ]] && break
  sleep 2
done
echo "web local: $codigo"
if [[ "$codigo" != 200 ]]; then
  echo "La web no respondió en 30 s: revisá '$COMPOSE logs web'."; exit 1
fi
curl -s "http://127.0.0.1:$PUERTO/api/health" || true; echo
