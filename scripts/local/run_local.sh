#!/usr/bin/env bash
# Levanta GymIA en local sin Docker: API principal (Flask) + servidor web que imita nginx.
# Requisitos: Postgres nativo corriendo y backend/main_api/.env con DATABASE_URL.
# Uso: scripts/local/run_local.sh   (Ctrl+C para detener todo)
# Variables opcionales: WEB_PORT (4343), API_PORT (5001), PYTHON (python3).

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
API_DIR="$ROOT/backend/main_api"
VENV="$API_DIR/.venv"
WEB_PORT="${WEB_PORT:-4343}"
API_PORT="${API_PORT:-5001}"
PYTHON="${PYTHON:-python3}"

fail() { printf "[ERROR] %s\n" "$1" >&2; exit 1; }
info() { printf "[gymia] %s\n" "$1"; }

[[ -f "$API_DIR/.env" ]] || fail "Falta $API_DIR/.env (copiá .env.example y apuntá DATABASE_URL a tu Postgres local con postgresql+psycopg2://)."
grep -q '^DATABASE_URL=postgresql+psycopg2://' "$API_DIR/.env" \
  || info "Aviso: DATABASE_URL debería usar postgresql+psycopg2:// (SQLAlchemy 2.1 usa psycopg v3 por defecto)."

if command -v pg_isready >/dev/null 2>&1; then
  pg_isready -q || fail "Postgres no responde. Inicialo (ej: brew services start postgresql@18)."
fi

for port in "$WEB_PORT" "$API_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    fail "El puerto $port ya está en uso."
  fi
done

if [[ ! -x "$VENV/bin/python" ]]; then
  info "Creando entorno virtual en $VENV"
  "$PYTHON" -m venv "$VENV"
  # psycopg2-binary 2.9.9 (fijado para Docker) no tiene wheel para Python 3.13: se instala uno más nuevo solo en local.
  grep -v '^psycopg2' "$API_DIR/requirements.txt" > "$VENV/requirements-local.txt"
  "$VENV/bin/pip" install -q -r "$VENV/requirements-local.txt" requests "psycopg2-binary>=2.9.10"
fi

UPLOAD_FOLDER="${UPLOAD_FOLDER:-$API_DIR/uploads}"
mkdir -p "$UPLOAD_FOLDER"
export UPLOAD_FOLDER PORT="$API_PORT"

info "Creando/actualizando tablas"
(cd "$API_DIR" && "$VENV/bin/python" -c "import app" >/dev/null)

pids=()
cleanup() {
  info "Deteniendo servicios"
  # pkill -P: el reloader de Flask (DEBUG=true) deja un proceso hijo que también hay que cortar.
  for pid in ${pids[@]+"${pids[@]}"}; do
    pkill -P "$pid" 2>/dev/null || true
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

info "API principal en http://127.0.0.1:$API_PORT"
(cd "$API_DIR" && exec "$VENV/bin/python" app.py) &
pids+=($!)

for _ in $(seq 1 40); do
  curl -sf "http://127.0.0.1:$API_PORT/api/v1/health" >/dev/null && break
  sleep 0.25
done
curl -sf "http://127.0.0.1:$API_PORT/api/v1/health" >/dev/null || fail "La API no respondió en el puerto $API_PORT."

"$PYTHON" "$ROOT/scripts/local/dev_server.py" "$ROOT/docker/html" "$WEB_PORT" "http://127.0.0.1:$API_PORT" &
pids+=($!)

# Avisos automáticos por WhatsApp: solo mandan si un gimnasio los activó en Config. Gimnasio.
(cd "$API_DIR" && exec "$VENV/bin/python" notify_worker.py --loop 900) &
pids+=($!)

info "Listo: http://localhost:$WEB_PORT  (Ctrl+C para detener)"
# bash 3.2 (macOS) no tiene `wait -n`: se sale cuando cualquiera de los dos procesos termina.
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do
  sleep 1
done
info "Uno de los servicios terminó."
