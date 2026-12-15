#!/usr/bin/env bash
# Programa el backup diario de la Suite GymIA (3:45, después del de suite-notarial). Como root;
# se puede repetir sin duplicar nada.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Correr como root."; exit 1; }
cat > /etc/cron.d/suite-gymia <<'CRON'
# Suite GymIA: backup diario de la base y los logos (deploy/backup.sh).
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
45 3 * * * root /opt/suite-gymia/deploy/backup.sh >> /var/log/suite-gymia-backup.log 2>&1
CRON
chmod 644 /etc/cron.d/suite-gymia
cat > /etc/logrotate.d/suite-gymia <<'ROT'
/var/log/suite-gymia-backup.log {
    monthly
    rotate 6
    compress
    missingok
    notifempty
}
ROT
echo "Listo: backup todos los días a las 3:45 (registro en /var/log/suite-gymia-backup.log)."
