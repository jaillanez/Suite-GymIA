# Instalación en el servidor compartido

La Suite GymIA corre en el VPS de suite-turnos y suite-notarial, **independiente** de ellos:
proyecto Docker propio (`suite-gymia`), base PostgreSQL propia en su contenedor, volúmenes, red
interna y claves propias en `deploy/.env.server`. Lo único compartido es el Caddy de suite-turnos,
que publica el dominio con HTTPS automático (no hace falta `scripts/server/enable_https.sh`, que es
para un servidor solo).

```
Internet ──HTTPS──> Caddy (suite-turnos) ──> suite-gymia-web (nginx: docker/html + /api + /uploads)
                                                   └──> api (Flask/gunicorn) ──> postgres
```

No se levantan la API de facturación ni el servicio `notifier` (los avisos de WhatsApp se mandan a
mano desde Caja → Por vencer).

## Primera instalación (como root)

```bash
git clone -b main https://github.com/jaillanez/Suite-GymIA.git /opt/suite-gymia
cd /opt/suite-gymia && ./deploy/generar-claves.sh && ./deploy/deploy.sh
```

Primer administrador (pide email, nombre y contraseña por teclado):

```bash
cd /opt/suite-gymia && docker compose --env-file deploy/.env.server -f deploy/compose.server.yml run --rm api python admin_cli.py create-admin
```

Después entra con ese email y crea el gimnasio desde Configuración.

## Dominio en el Caddy compartido

El dominio tiene que apuntar (registro A) a la IP del servidor antes de agregarlo: Caddy pide el
certificado en ese momento.

```bash
bash /opt/suite-gymia/deploy/agregar-a-caddy.sh --verificar   # solo compara, no cambia nada
bash /opt/suite-gymia/deploy/agregar-a-caddy.sh DOMINIO
```

Usa el mismo candado que el script de suite-notarial y las mismas verificaciones: si el Caddyfile
del disco no produce la configuración en ejecución, no toca nada.

## Dominio definitivo: alma.net.ar

Hoy la app está en `gymia.173-212-195-122.sslip.io`, que sigue andando después del cambio. Cuando
NIC Argentina confirme el registro:

1. En el DNS donde se delegue el dominio, dos registros A hacia `173.212.195.122`: `alma.net.ar`
   y `www.alma.net.ar`.
2. Verificar que ya resuelvan (`dig +short alma.net.ar` y `dig +short www.alma.net.ar` devuelven la IP).
3. En el servidor, como root:

```bash
bash /opt/suite-gymia/deploy/agregar-a-caddy.sh alma.net.ar && bash /opt/suite-gymia/deploy/agregar-a-caddy.sh www.alma.net.ar
```

Caddy saca solo los certificados. La app no tiene el dominio escrito en ningún lado (la marca
está en `docker/html/app/core/brand.js` y `backend/main_api/brand.py`), así que no hace falta
otro deploy.

Fuera del código, nada que cambiar por ahora: Mercado Pago no está configurado (sus direcciones de
aviso se cargarían con el dominio nuevo) y no se usan plantillas de WhatsApp de Meta.

## Actualizar

```bash
cd /opt/suite-gymia && ./deploy/deploy.sh
```

Hace `git pull` de main: primero hay que subir los cambios.

## Backups

`deploy/backup.sh` guarda la base y los logos en `/opt/backups/suite-gymia` (14 días).
`deploy/instalar-cron.sh` lo programa todos los días a las 3:45. Guardar una copia de
`deploy/.env.server` fuera del servidor.

Restaurar (pérdida de la base):

```bash
cd /opt/suite-gymia
C="docker compose --env-file deploy/.env.server -f deploy/compose.server.yml"
$C stop api web
$C exec -T postgres pg_restore -U gymia_user -d gymia --clean --if-exists < /opt/backups/suite-gymia/base-AAAAMMDD-HHMM.dump
$C up -d
```
