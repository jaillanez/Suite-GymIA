#!/usr/bin/env bash
# Backup diario de la Suite GymIA: base (pg_dump) y archivos subidos (logos). Guarda en
# /opt/backups/suite-gymia y conserva BACKUP_DIAS días (14). Lo programa deploy/instalar-cron.sh.
set -euo pipefail
cd /opt/suite-gymia
COMPOSE="docker compose --env-file deploy/.env.server -f deploy/compose.server.yml"
DESTINO=/opt/backups/suite-gymia
DIAS=${BACKUP_DIAS:-14}
FECHA=$(date +%Y%m%d-%H%M)
mkdir -p "$DESTINO" && chmod 700 "$DESTINO"

exec 9>"$DESTINO/.lock"
flock -n 9 || { echo "$(date -Is) ERROR: ya hay un backup en curso"; exit 1; }

BASE="$DESTINO/base-$FECHA.dump"
ARCHIVOS="$DESTINO/archivos-$FECHA.tar.gz"
trap 'rm -f "$BASE.tmp" "$ARCHIVOS.tmp"' EXIT

$COMPOSE exec -T postgres pg_dump -U gymia_user -Fc gymia </dev/null > "$BASE.tmp"
$COMPOSE exec -T api tar -C /app -czf - uploads </dev/null > "$ARCHIVOS.tmp"

[[ -s "$BASE.tmp" ]] || { echo "$(date -Is) ERROR: dump vacío"; exit 1; }
$COMPOSE exec -T postgres pg_restore --list < "$BASE.tmp" > /dev/null \
  || { echo "$(date -Is) ERROR: el dump no se puede leer"; exit 1; }
tar -tzf "$ARCHIVOS.tmp" > /dev/null || { echo "$(date -Is) ERROR: archivo de uploads dañado"; exit 1; }

mv "$BASE.tmp" "$BASE" && mv "$ARCHIVOS.tmp" "$ARCHIVOS"
chmod 600 "$BASE" "$ARCHIVOS"
(cd "$DESTINO" && sha256sum "$(basename "$BASE")" "$(basename "$ARCHIVOS")" > "suma-$FECHA.sha256")

find "$DESTINO" -maxdepth 1 -type f \( -name 'base-*' -o -name 'archivos-*' -o -name 'suma-*' \) \
  -mtime +"$DIAS" -delete
echo "$(date -Is) backup OK: $(du -sh "$BASE" | cut -f1) base, $(du -sh "$ARCHIVOS" | cut -f1) archivos"
