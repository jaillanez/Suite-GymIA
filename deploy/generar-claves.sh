#!/usr/bin/env bash
# Completa en deploy/.env.server las claves internas que estén vacías (contraseña de la base,
# SECRET_KEY y JWT_SECRET_KEY). No muestra ningún valor y no toca las que ya tienen contenido:
# correrlo dos veces es inocuo. Ojo: cambiar JWT_SECRET_KEY cierra todas las sesiones, y
# DB_PASSWORD solo se usa al crear la base (cambiarla después no cambia la de Postgres).
set -euo pipefail
umask 077
cd "$(dirname "$0")"
ENV_FILE=.env.server
[[ -f $ENV_FILE ]] || { install -m 600 .env.server.example "$ENV_FILE"; echo "Creado $ENV_FILE desde la plantilla."; }
chmod 600 "$ENV_FILE"

python3 - "$ENV_FILE" <<'PY'
import os, secrets, sys, tempfile

ruta = sys.argv[1]
generadores = {
    "DB_PASSWORD": lambda: secrets.token_hex(24),
    "SECRET_KEY": lambda: secrets.token_urlsafe(48),
    "JWT_SECRET_KEY": lambda: secrets.token_urlsafe(48),
}
with open(ruta) as f:
    lineas = f.read().splitlines()
for clave, generar in generadores.items():
    actual = [i for i, l in enumerate(lineas) if l.startswith(f"{clave}=")]
    if actual and lineas[actual[-1]] != f"{clave}=":
        print(f"  {clave}: ya tenía valor, sin cambios")
        continue
    nueva = f"{clave}={generar()}"
    if actual:
        lineas[actual[-1]] = nueva
    else:
        lineas.append(nueva)
    print(f"  {clave}: generada")
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(ruta)), prefix=".env.")
with os.fdopen(fd, "w") as f:
    f.write("\n".join(lineas) + "\n")
os.chmod(tmp, 0o600)
os.replace(tmp, ruta)
PY
echo "Listo. Guardá una copia de deploy/$ENV_FILE fuera del servidor."
