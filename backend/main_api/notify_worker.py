"""Proceso de avisos automáticos: WhatsApp (vencimiento del abono) y notificaciones de la app (clases por usar).

Uso:
    python notify_worker.py --once          # una pasada y termina (para cron)
    python notify_worker.py --loop 900      # una pasada cada 15 minutos (servicio de docker / run_local.sh)

Cada pasada recorre los gimnasios con el aviso activado y manda lo que corresponde según su hora de envío.
Un candado de Postgres evita que dos procesos trabajen a la vez; igual, cada aviso tiene una fila única,
así que nunca se manda dos veces.
"""
import argparse
import logging
import time

from sqlalchemy import text

from app import (
    GymSettings,
    WhatsAppSettings,
    app,
    db,
    local_now,
    send_expiry_reminders,
    send_morning_summaries,
    send_progress_notices,
    send_use_classes_reminders,
)

# Las notificaciones de la app solo salen en horario razonable.
PUSH_HOURS = range(10, 20)

LOCK_ID = 7425001  # Identificador del candado de este proceso en Postgres.
logger = logging.getLogger('gymia.notify_worker')


def run_once():
    with app.app_context():
        is_postgres = db.engine.dialect.name == 'postgresql'
        with db.engine.connect() as lock_conn:
            if is_postgres and not lock_conn.execute(text('SELECT pg_try_advisory_lock(:id)'), {'id': LOCK_ID}).scalar():
                logger.info('Otro proceso de avisos está trabajando: se saltea esta pasada.')
                return
            try:
                for config in WhatsAppSettings.query.filter_by(enabled=True).all():
                    gym = db.session.get(GymSettings, config.gym_settings_id)
                    if not gym:
                        continue
                    try:
                        summary = send_expiry_reminders(gym, config, local_now())
                    except Exception:  # Un gimnasio con problemas no frena a los demás.
                        db.session.rollback()
                        logger.exception('Falló la pasada de avisos del gimnasio %s', gym.id)
                        continue
                    if summary['sent'] or summary['failed'] or summary['skipped']:
                        logger.info('Gimnasio %s: %s', gym.id, summary)
                if local_now().hour in PUSH_HOURS:
                    try:
                        sent = send_use_classes_reminders(local_now())
                        if sent:
                            logger.info('Avisos de clases por usar: %s', sent)
                    except Exception:
                        db.session.rollback()
                        logger.exception('Falló el aviso de clases por usar')
                if local_now().hour in PUSH_HOURS:
                    try:
                        sent = send_progress_notices(local_now())
                        if sent:
                            logger.info('Avisos de avances y festejos: %s', sent)
                    except Exception:
                        db.session.rollback()
                        logger.exception('Falló el aviso de avances')
                try:
                    sent = send_morning_summaries(local_now())
                    if sent:
                        logger.info('Resúmenes de la mañana enviados: %s', sent)
                except Exception:
                    db.session.rollback()
                    logger.exception('Falló el resumen de la mañana')
            finally:
                db.session.remove()
                if is_postgres:
                    lock_conn.execute(text('SELECT pg_advisory_unlock(:id)'), {'id': LOCK_ID})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--once', action='store_true')
    group.add_argument('--loop', type=int, metavar='SEGUNDOS')
    args = parser.parse_args()
    if args.once:
        run_once()
        return
    interval = max(args.loop, 60)
    logger.info('Avisos automáticos: una pasada cada %s segundos', interval)
    while True:
        try:
            run_once()
        except Exception:
            logger.exception('Falló la pasada de avisos')
        time.sleep(interval)


if __name__ == '__main__':
    main()
