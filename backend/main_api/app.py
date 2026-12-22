import os
import re
import uuid
import secrets
import logging
import json
import threading
import time as time_module
import requests
from flask import Flask, request, jsonify, g
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt, get_jwt_identity, verify_jwt_in_request
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from dotenv import load_dotenv
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import mercadopago
from werkzeug.exceptions import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy import inspect, null, text
from member_profile import (
    age_on,
    medical_certificate_status,
    plan_status_for,
    validate_member_update,
    validate_new_password,
    validate_self_details,
)
from auth_rules import (
    MAX_FAILURES_PER_ACCOUNT,
    MAX_FAILURES_PER_IP,
    login_lock_remaining,
    parse_login_identifier,
    register_failure,
    session_lifetime,
    should_renew,
)
from brand import ASSISTANT_NAME, BRAND_NAME
import assistant as assistant_rules
import overview as overview_rules
import push as push_service
import recovery as recovery_rules
import passkeys as passkey_rules
import promo as promo_rules
import holidays as holiday_rules
import instructors as instructor_rules
import intake as intake_rules
import morning as morning_rules
import drift as drift_rules
import birthdays as birthday_rules
import progress as progress_rules
import webauthn
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria, AuthenticatorTransport,
                                      PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement)
from pwa import build_web_manifest
from booking_rules import booking_error, can_cancel_without_penalty, local_now, to_local_naive
from membership_types import (
    parse_start_date,
    period_end,
    renewal_start,
    validate_duration_limit,
    validate_membership_type,
)
from payments import (
    cash_summary,
    contract_balance,
    signed_amount,
    validate_payment,
    validate_void_reason,
    whatsapp_number,
)
from membership_types import parse_money
from whatsapp import (
    DEFAULT_DAYS_BEFORE,
    DEFAULT_LANGUAGE,
    DEFAULT_SEND_HOUR,
    KIND_EXPIRY,
    build_template_message,
    is_send_time,
    mask_token,
    missing_for_enable,
    parse_send_response,
    reminder_params,
    should_retry,
    validate_whatsapp_settings,
)
from member_import import (
    ImportFileError,
    build_member_rows,
    fields_spec,
    normalize_header,
    preview_cell_text,
    read_table,
    suggest_mapping,
    validate_mapping,
)

load_dotenv()

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gymia.main_api")

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', 'jwt-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///gymia.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)
# Duración de la sesión (ver issue_token): larga para alumnos en el celular, una jornada para el equipo.
MEMBER_SESSION_DAYS = int(os.getenv('MEMBER_SESSION_DAYS', '90'))
STAFF_SESSION_HOURS = int(os.getenv('STAFF_SESSION_HOURS', '12'))
app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER', '/app/uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def build_error_response(message, status_code=400, code='bad_request'):
    payload = {
        'success': False,
        'error': message,
        'code': code,
        'correlation_id': getattr(g, 'correlation_id', None)
    }
    return jsonify(payload), status_code


def get_authenticated_user():
    user_id = int(get_jwt_identity())
    return User.query.get(user_id)


STAFF_ROLE = 'recepcion'


def is_active_staff(user):
    """Usuario de recepción habilitado y atado a un gimnasio."""
    return bool(user and user.role == STAFF_ROLE and user.app_access_enabled is not False and user.gym_settings_id)


def require_admin_or_403(require_gym=True, allow_staff=False):
    """Admin autenticado. Por defecto exige que tenga gimnasio: sin él, los filtros por tenant
    de los endpoints quedarían vacíos y verían datos de todos los gimnasios.
    Solo la configuración del propio gimnasio (crearlo, subir logo) usa require_gym=False.
    allow_staff deja pasar también a recepción (turnos, alumnos, cobros y caja)."""
    user = get_authenticated_user()
    if not user or (user.role != 'admin' and not (allow_staff and is_active_staff(user))):
        return None, build_error_response('Acceso denegado', 403, 'forbidden')
    if require_gym and not get_gym_settings_for_user(user):
        return None, build_error_response(
            'Configurá tu gimnasio en "Config. Gimnasio" para usar el panel', 403, 'gym_not_configured')
    return user, None


def replay_idempotent_response(endpoint, user_id=None):
    idempotency_key = request.headers.get('Idempotency-Key')
    if not idempotency_key:
        return None, None

    saved = IdempotencyRequest.query.filter_by(
        key=idempotency_key,
        endpoint=endpoint,
        user_id=user_id
    ).first()
    if not saved:
        return None, idempotency_key

    try:
        payload = json.loads(saved.response_body)
    except json.JSONDecodeError:
        payload = {'success': False, 'error': 'Respuesta idempotente inválida'}

    payload['idempotent_replay'] = True
    return (jsonify(payload), saved.status_code), idempotency_key


def store_idempotent_response(idempotency_key, endpoint, user_id, payload, status_code):
    if not idempotency_key:
        return

    saved = IdempotencyRequest(
        key=idempotency_key,
        endpoint=endpoint,
        user_id=user_id,
        response_body=json.dumps(payload),
        status_code=status_code,
    )
    db.session.add(saved)


def parse_iso_datetime(raw_value):
    if not raw_value:
        return None
    try:
        # Las clases se guardan en hora local sin zona: si llega con zona, se convierte.
        return to_local_naive(datetime.fromisoformat(raw_value.replace('Z', '+00:00')))
    except Exception:
        return None


def parse_iso_date(raw_value):
    if raw_value in (None, ''):
        return None
    try:
        return datetime.fromisoformat(str(raw_value)).date()
    except Exception:
        return None


def parse_bool(raw_value):
    if isinstance(raw_value, bool):
        return raw_value
    if raw_value is None:
        return False
    if isinstance(raw_value, (int, float)):
        return bool(raw_value)
    value = str(raw_value).strip().lower()
    return value in {'1', 'true', 't', 'yes', 'y', 'si', 'on'}


def create_audit_log(action, entity_type, entity_id=None, actor_user_id=None, detail=None):
    log_entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        detail=detail,
        correlation_id=getattr(g, 'correlation_id', None)
    )
    db.session.add(log_entry)


def get_role_or_403(allowed_roles):
    user = get_authenticated_user()
    if not user or user.role not in allowed_roles:
        return None, build_error_response('Acceso denegado', 403, 'forbidden')
    return user, None


@app.before_request
def set_correlation_context():
    incoming_id = request.headers.get('X-Correlation-ID')
    g.correlation_id = incoming_id or str(uuid.uuid4())


@app.after_request
def add_correlation_header(response):
    response.headers['X-Correlation-ID'] = getattr(g, 'correlation_id', '')
    return response


@app.errorhandler(HTTPException)
def handle_http_exception(error):
    if request.path.startswith('/api/'):
        return build_error_response(error.description, error.code, 'http_error')
    return error


@app.errorhandler(Exception)
def handle_unexpected_exception(error):
    logger.exception('Unhandled error in main API [%s]', getattr(g, 'correlation_id', 'no-correlation-id'))
    if request.path.startswith('/api/'):
        return build_error_response('Error interno del servidor', 500, 'internal_error')
    raise error

CORS(app)
jwt = JWTManager(app)


@jwt.token_in_blocklist_loader
def is_token_revoked(_jwt_header, jwt_payload):
    """Una sesión deja de valer si el usuario no existe, perdió el acceso o cambió la contraseña después."""
    try:
        user = db.session.get(User, int(jwt_payload.get('sub')))
    except (TypeError, ValueError):
        return True
    return (not user or user.app_access_enabled is False
            or int(jwt_payload.get('tv', 0)) != int(user.token_version or 0))
bcrypt = Bcrypt(app)
db = SQLAlchemy(app)

mp = mercadopago.SDK(os.getenv('MP_ACCESS_TOKEN'))


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    # Nullable: socios importados pueden no tener email (no pueden iniciar sesión hasta cargarlo).
    email = db.Column(db.String(120), unique=True, nullable=True)
    password = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100))
    avatar_initials = db.Column(db.String(2))
    plan = db.Column(db.String(50), default='mensual')
    plan_status = db.Column(db.String(20), default='active')
    plan_end_date = db.Column(db.Date)
    membership_start = db.Column(db.Date)
    current_weight = db.Column(db.Float)
    target_weight = db.Column(db.Float)
    height = db.Column(db.Float)
    class_credits = db.Column(db.Integer, default=0)
    class_credits_total = db.Column(db.Integer, default=0)
    class_credits_from = db.Column(db.Date)
    class_credits_until = db.Column(db.Date)
    dni = db.Column(db.String(20))
    # Sube al cambiar la contraseña o quitar el acceso: invalida las sesiones abiertas en otros dispositivos.
    token_version = db.Column(db.Integer, default=0, nullable=False)
    phone = db.Column(db.String(50))
    birth_date = db.Column(db.Date)
    medical_certificate_until = db.Column(db.Date)
    notes = db.Column(db.Text)
    # False para socios importados hasta que el admin les asigne una contraseña.
    app_access_enabled = db.Column(db.Boolean, default=True)
    # Tipo de abono asignado; `plan` guarda su nombre para las pantallas que solo muestran texto.
    membership_type_id = db.Column(db.Integer, db.ForeignKey('membership_types.id'), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    role = db.Column(db.String(20), default='cliente')
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=True)
    # La alumna elige si el estudio ve sus avances (fotos y respuestas). Por defecto, no.
    progress_shared = db.Column(db.Boolean, default=False, nullable=False)
    # True si la contraseña la puso el estudio: hasta que la alumna elija la suya, «Mis avances» queda cerrado
    # (así nadie del estudio entra como ella a ver sus fotos privadas).
    password_by_staff = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class GymSettings(db.Model):
    __tablename__ = 'gym_settings'
    id = db.Column(db.Integer, primary_key=True)
    gym_name = db.Column(db.String(100), default='Mi Gimnasio')
    gym_subdomain = db.Column(db.String(50), unique=True)
    address = db.Column(db.String(255))
    phone = db.Column(db.String(50))
    email = db.Column(db.String(120))
    logo_url = db.Column(db.String(500))
    primary_color = db.Column(db.String(7), default='#1a5f66')
    secondary_color = db.Column(db.String(7), default='#e68a00')
    cancel_without_penalty_hours = db.Column(db.Integer, default=1)
    # False: cada alumno ve y reserva solo en su sucursal.
    members_can_use_all_branches = db.Column(db.Boolean, default=False)
    # True: cada sucursal tiene su caja (se cierra por separado). False: una sola caja.
    cash_per_branch = db.Column(db.Boolean, default=False)
    admin_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Branch(db.Model):
    """Sucursal de un gimnasio. Un gimnasio sin sucursales funciona como siempre."""
    __tablename__ = 'branches'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    address = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class MembershipType(db.Model):
    """Abono que ofrece un gimnasio (p. ej. "Mensual libre", "2 veces por semana", "Pase diario")."""
    __tablename__ = 'membership_types'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    description = db.Column(db.String(500))
    price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    duration_unit = db.Column(db.String(10), nullable=False, default='month')  # day | week | month
    duration_count = db.Column(db.Integer, nullable=False, default=1)
    # Clases por período; NULL = libre (reservar no consume créditos).
    class_credits = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MembershipContract(db.Model):
    """Cada abono asignado a un socio, con las condiciones de ese momento.

    El contrato en curso ('current') se usa a través de users.plan_* y users.class_credits*.
    Una renovación anticipada queda 'upcoming' con sus propias clases hasta que empieza.
    """
    __tablename__ = 'membership_contracts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    membership_type_id = db.Column(db.Integer, db.ForeignKey('membership_types.id'), nullable=False)
    name = db.Column(db.String(60), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    starts_on = db.Column(db.Date, nullable=False)
    ends_on = db.Column(db.Date, nullable=False)
    credits_total = db.Column(db.Integer, nullable=True)  # NULL = libre
    # Solo se usa mientras está 'upcoming'; al empezar pasa a users.class_credits.
    credits_left = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), nullable=False)  # upcoming | current | finished | replaced | cancelled
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Payment(db.Model):
    """Movimiento de caja: cobro a un alumno, otro ingreso o egreso. No se borra: se anula con motivo."""
    __tablename__ = 'payments'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('membership_contracts.id'), nullable=True, index=True)
    kind = db.Column(db.String(10), nullable=False, default='payment')  # payment | income | expense
    method = db.Column(db.String(12), nullable=False)  # efectivo | billetera | banco
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    description = db.Column(db.String(200))
    paid_on = db.Column(db.Date, nullable=False, index=True)  # día de caja
    recorded_at = db.Column(db.DateTime, nullable=False)  # hora local en que se cargó
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    voided_at = db.Column(db.DateTime)
    voided_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    void_reason = db.Column(db.String(200))


class AssistantAction(db.Model):
    """Acción que propuso el asistente del panel y espera que la persona la confirme (o la cancele)."""
    __tablename__ = 'assistant_actions'
    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False)
    tool = db.Column(db.String(40), nullable=False)
    summary = db.Column(db.Text, nullable=False)
    request_json = db.Column(db.Text, nullable=False)  # {method, path, json, query}
    status = db.Column(db.String(12), nullable=False, default='pending')  # pending|running|done|failed|cancelled
    result = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime)


class WhatsAppSettings(db.Model):
    """Credenciales y reglas del aviso automático por WhatsApp de un gimnasio. El token nunca sale de la API."""
    __tablename__ = 'whatsapp_settings'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, unique=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    phone_number_id = db.Column(db.String(40))
    access_token = db.Column(db.Text)
    template_name = db.Column(db.String(512))
    template_language = db.Column(db.String(10), nullable=False, default=DEFAULT_LANGUAGE)
    days_before = db.Column(db.Integer, nullable=False, default=DEFAULT_DAYS_BEFORE)
    send_hour = db.Column(db.Integer, nullable=False, default=DEFAULT_SEND_HOUR)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WhatsAppNotification(db.Model):
    """Un aviso por alumno y vencimiento: la clave única impide mandarlo dos veces."""
    __tablename__ = 'whatsapp_notifications'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    kind = db.Column(db.String(30), nullable=False)
    reference_date = db.Column(db.Date, nullable=False)
    phone = db.Column(db.String(20))
    status = db.Column(db.String(10), nullable=False, default='pending')  # pending, sent, failed, skipped
    attempts = db.Column(db.Integer, nullable=False, default=0)
    provider_message_id = db.Column(db.String(120))
    error = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_attempt_at = db.Column(db.DateTime)
    sent_at = db.Column(db.DateTime)

    __table_args__ = (db.UniqueConstraint('user_id', 'kind', 'reference_date', name='uq_whatsapp_notification'),)


class PushSubscription(db.Model):
    """Un celular o navegador que aceptó recibir notificaciones de la app."""
    __tablename__ = 'push_subscriptions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    endpoint = db.Column(db.Text, nullable=False)
    p256dh = db.Column(db.String(200), nullable=False)
    auth = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_sent_at = db.Column(db.DateTime)

    # Una fila por cuenta y celular: una suscripción nunca pasa de una cuenta a otra.
    __table_args__ = (db.UniqueConstraint('user_id', 'endpoint', name='uq_push_subscription_user_endpoint'),)


class PushNotice(db.Model):
    """Aviso ya dado a un alumno (clave única: el mismo lugar o vencimiento no se avisa dos veces)."""
    __tablename__ = 'push_notices'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    kind = db.Column(db.String(30), nullable=False)
    ref = db.Column(db.String(60), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    __table_args__ = (db.UniqueConstraint('user_id', 'kind', 'ref', name='uq_push_notice'),)


class PushKeys(db.Model):
    """Claves VAPID del servidor, creadas una sola vez (si no vienen por variables de entorno)."""
    __tablename__ = 'push_keys'
    id = db.Column(db.Integer, primary_key=True)
    public_key = db.Column(db.String(200), nullable=False)
    private_key = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class PasskeyCredential(db.Model):
    """Llave de acceso de un celular o compu: permite entrar con huella, cara, patrón o PIN sin escribir la clave."""
    __tablename__ = 'passkey_credentials'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    credential_id = db.Column(db.String(1400), nullable=False, unique=True)  # base64url
    public_key = db.Column(db.LargeBinary, nullable=False)
    sign_count = db.Column(db.Integer, nullable=False, default=0)
    transports = db.Column(db.String(120))
    label = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_used_at = db.Column(db.DateTime)


class WebAuthnChallenge(db.Model):
    """Pedido de huella pendiente. Se usa una sola vez y vence a los pocos minutos (sirve con varios workers)."""
    __tablename__ = 'webauthn_challenges'
    id = db.Column(db.String(64), primary_key=True)
    purpose = db.Column(db.String(10), nullable=False)  # register | login
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    challenge = db.Column(db.String(200), nullable=False)
    client_ip = db.Column(db.String(64), index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)


class CashClosure(db.Model):
    """Cierre de caja de un día (por sucursal si el gimnasio separa las cajas). Después no se cargan ni anulan movimientos de ese día."""
    __tablename__ = 'cash_closures'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    day = db.Column(db.Date, nullable=False)
    expected_cash = db.Column(db.Numeric(12, 2), nullable=False)
    counted_cash = db.Column(db.Numeric(12, 2), nullable=False)
    summary = db.Column(db.Text)  # totales por medio de pago al cerrar (JSON)
    note = db.Column(db.String(300))
    closed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    closed_at = db.Column(db.DateTime, nullable=False)


class Routine(db.Model):
    __tablename__ = 'routines'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    name = db.Column(db.String(100), nullable=False)
    muscle_group = db.Column(db.String(50))
    exercises = db.Column(db.JSON)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class WorkoutLog(db.Model):
    __tablename__ = 'workout_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    routine_id = db.Column(db.Integer, db.ForeignKey('routines.id'))
    date = db.Column(db.Date)
    duration_minutes = db.Column(db.Integer)
    calories_burned = db.Column(db.Integer)
    exercises_completed = db.Column(db.JSON)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Progress(db.Model):
    __tablename__ = 'progress'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    date = db.Column(db.Date)
    weight = db.Column(db.Float)
    body_fat = db.Column(db.Float)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Schedule(db.Model):
    __tablename__ = 'schedules'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    class_type = db.Column(db.String(50))
    instructor = db.Column(db.String(100))
    date = db.Column(db.DateTime)
    room = db.Column(db.String(50))
    status = db.Column(db.String(20), default='confirmed')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Invoice(db.Model):
    __tablename__ = 'invoices'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    invoice_number = db.Column(db.String(50))
    date = db.Column(db.Date)
    description = db.Column(db.String(255))
    amount = db.Column(db.Float)
    status = db.Column(db.String(20), default='pending')
    payment_method = db.Column(db.String(50))
    transaction_id = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class AccessLog(db.Model):
    __tablename__ = 'access_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    access_type = db.Column(db.String(20))
    qr_code = db.Column(db.String(100))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class LoginAttempt(db.Model):
    """Intentos fallidos de ingreso por usuario o por conexión, para frenar la prueba de claves."""
    __tablename__ = 'login_attempts'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(200), unique=True, nullable=False)
    failures = db.Column(db.Integer, default=0, nullable=False)
    window_start = db.Column(db.DateTime)


class IdempotencyRequest(db.Model):
    __tablename__ = 'idempotency_requests'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(128), nullable=False)
    endpoint = db.Column(db.String(120), nullable=False)
    user_id = db.Column(db.Integer, nullable=True)
    response_body = db.Column(db.Text, nullable=False)
    status_code = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('key', 'endpoint', 'user_id', name='uq_idempotency_key_endpoint_user'),
    )


class ClassSession(db.Model):
    __tablename__ = 'class_sessions'
    id = db.Column(db.Integer, primary_key=True)
    class_type = db.Column(db.String(80), nullable=False)
    instructor = db.Column(db.String(100), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    room = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=15)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    recurrence_id = db.Column(db.Integer, db.ForeignKey('class_recurrence_rules.id'), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    # Feriado que la suspendió: al borrar el feriado la clase vuelve. NULL = activa o suspendida a mano.
    holiday_id = db.Column(db.Integer, db.ForeignKey('studio_holidays.id'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Instructor(db.Model):
    """Ficha de un profesor: especialidades y una presentación corta. Se une a sus clases por nombre."""
    __tablename__ = 'instructors'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    specialties = db.Column(db.JSON, nullable=False, default=list)
    bio = db.Column(db.String(240))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MemberIntake(db.Model):
    """Respuestas de «Primera visita»: objetivo, molestias, experiencia, edad y horario. Una por alumna.
    Son datos de salud: solo los ven la alumna y el estudio (no van al asistente ni a terceros)."""
    __tablename__ = 'member_intakes'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    goal = db.Column(db.String(30), nullable=False)
    conditions = db.Column(db.JSON, nullable=False, default=list)
    experience = db.Column(db.String(30), nullable=False)
    age_range = db.Column(db.String(30), nullable=False)
    preferred_times = db.Column(db.JSON, nullable=False, default=list)
    notes = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def answers(self):
        return {'goal': self.goal, 'conditions': list(self.conditions or []), 'experience': self.experience,
                'age_range': self.age_range, 'preferred_times': list(self.preferred_times or []),
                'notes': self.notes or ''}


class MemberFollowup(db.Model):
    """El estudio contactó a una alumna que se estaba alejando (WhatsApp, llamada o en persona).
    Sirve para no escribirle dos veces y para contar cuántas volvieron después del mensaje."""
    __tablename__ = 'member_followups'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False, default='drift')
    channel = db.Column(db.String(20), nullable=False, default='whatsapp')
    note = db.Column(db.String(300))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class ProgressCheck(db.Model):
    """Un control de avance de la alumna: foto (opcional) y 3 respuestas de 1 a 5. El primero es «el antes».
    La foto vive en una carpeta privada (no se sirve por /uploads) y solo sale por endpoints con sesión."""
    __tablename__ = 'progress_checks'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=True, index=True)
    taken_on = db.Column(db.Date, nullable=False)
    photo_file = db.Column(db.String(80))
    back = db.Column(db.SmallInteger)
    energy = db.Column(db.SmallInteger)
    flexibility = db.Column(db.SmallInteger)
    note = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class StudioHoliday(db.Model):
    """Día sin clases del estudio (feriado o cierre). Sin sucursal vale para todas."""
    __tablename__ = 'studio_holidays'
    __table_args__ = (db.UniqueConstraint('gym_settings_id', 'date', 'branch_id', name='uq_studio_holiday'),)
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ClassRecurrenceRule(db.Model):
    __tablename__ = 'class_recurrence_rules'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=False)
    class_type = db.Column(db.String(80), nullable=False)
    instructor = db.Column(db.String(100), nullable=False)
    room = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=15)
    anchor_starts_at = db.Column(db.DateTime, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branches.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ClassBooking(db.Model):
    __tablename__ = 'class_bookings'
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('class_sessions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='confirmed')
    waitlist_position = db.Column(db.Integer, nullable=True)
    # De dónde salió la clase: free | current | contract:<id>. NULL en reservas viejas o en espera.
    credit_source = db.Column(db.String(30), nullable=True)
    attended = db.Column(db.Boolean, nullable=True)  # None = sin marcar; lo marca el estudio en Turnos
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('session_id', 'user_id', name='uq_session_booking_user'),
    )


class PublicClassBooking(db.Model):
    __tablename__ = 'public_class_bookings'
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('class_sessions.id'), nullable=True)
    class_type = db.Column(db.String(80), nullable=False)
    day = db.Column(db.String(20), nullable=False)
    time = db.Column(db.String(10), nullable=False)
    client_name = db.Column(db.String(120), nullable=False)
    client_email = db.Column(db.String(120), nullable=False)
    client_phone = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='confirmed')
    waitlist_position = db.Column(db.Integer, nullable=True)
    # De dónde salió la clase: free | current | contract:<id>. NULL en reservas viejas o en espera.
    credit_source = db.Column(db.String(30), nullable=True)
    attended = db.Column(db.Boolean, nullable=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.Integer, nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.String(80), nullable=True)
    channel = db.Column(db.String(40), default='api')
    detail = db.Column(db.Text, nullable=True)
    correlation_id = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SupportConversation(db.Model):
    __tablename__ = 'support_conversations'
    id = db.Column(db.Integer, primary_key=True)
    gym_settings_id = db.Column(db.Integer, db.ForeignKey('gym_settings.id'), nullable=True)
    client_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    help_type = db.Column(db.String(20), nullable=False, default='gym')
    status = db.Column(db.String(20), nullable=False, default='open')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SupportMessage(db.Model):
    __tablename__ = 'support_messages'
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('support_conversations.id'), nullable=False)
    sender_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def ensure_schema_updates():
    inspector = inspect(db.engine)
    if db.engine.dialect.name == 'postgresql':
        # push_subscriptions nació con el endpoint único; ahora la clave es (cuenta, endpoint).
        db.session.execute(text('ALTER TABLE push_subscriptions DROP CONSTRAINT IF EXISTS push_subscriptions_endpoint_key'))
        db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_push_subscription_user_endpoint '
                                'ON push_subscriptions (user_id, endpoint)'))
        db.session.commit()
    session_columns = {col['name'] for col in inspector.get_columns('class_sessions')}
    if 'holiday_id' not in session_columns:
        db.session.execute(text('ALTER TABLE class_sessions ADD COLUMN holiday_id INTEGER REFERENCES studio_holidays(id)'))
        db.session.execute(text('CREATE INDEX IF NOT EXISTS ix_class_sessions_holiday_id ON class_sessions (holiday_id)'))
        db.session.commit()
    challenge_columns = {col['name'] for col in inspector.get_columns('webauthn_challenges')}
    if 'client_ip' not in challenge_columns:
        db.session.execute(text('ALTER TABLE webauthn_challenges ADD COLUMN client_ip VARCHAR(64)'))
        db.session.commit()
    user_columns = {col['name'] for col in inspector.get_columns('users')}
    if 'gym_settings_id' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN gym_settings_id INTEGER'))
        db.session.commit()
    if 'class_credits' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN class_credits INTEGER DEFAULT 0'))
        db.session.commit()
    if 'class_credits_total' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN class_credits_total INTEGER DEFAULT 0'))
        db.session.commit()
    if 'class_credits_from' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN class_credits_from DATE'))
        db.session.commit()
    if 'class_credits_until' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN class_credits_until DATE'))
        db.session.commit()
    member_profile_columns = {
        'dni': 'VARCHAR(20)',
        'phone': 'VARCHAR(50)',
        'birth_date': 'DATE',
        'medical_certificate_until': 'DATE',
        'notes': 'TEXT',
    }
    for column_name, column_type in member_profile_columns.items():
        if column_name not in user_columns:
            db.session.execute(text(f'ALTER TABLE users ADD COLUMN {column_name} {column_type}'))
            db.session.commit()
    if 'app_access_enabled' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN app_access_enabled BOOLEAN DEFAULT TRUE'))
        db.session.execute(text('UPDATE users SET app_access_enabled = TRUE WHERE app_access_enabled IS NULL'))
        db.session.commit()
    if 'password_by_staff' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN password_by_staff BOOLEAN NOT NULL DEFAULT FALSE'))
        # Falla cerrado: las alumnas que ya existían quedan marcadas, salvo las que cambiaron su contraseña ellas
        # mismas después de la última vez que se la puso el estudio (según la auditoría).
        db.session.execute(text("""
            UPDATE users u SET password_by_staff = TRUE
            WHERE COALESCE(u.role, 'cliente') = 'cliente'
              AND NOT EXISTS (
                SELECT 1 FROM audit_logs own
                WHERE own.action = 'password_changed' AND own.actor_user_id = u.id
                  AND own.entity_id = CAST(u.id AS VARCHAR)
                  AND own.created_at > COALESCE((
                    SELECT MAX(staff.created_at) FROM audit_logs staff
                    WHERE staff.action = 'member_password_set_by_admin' AND staff.entity_id = CAST(u.id AS VARCHAR)
                  ), TIMESTAMP '1900-01-01')
              )
        """))
        db.session.commit()
    if 'progress_shared' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN progress_shared BOOLEAN NOT NULL DEFAULT FALSE'))
        db.session.commit()
    if 'token_version' not in user_columns:
        db.session.execute(text('ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0'))
        db.session.commit()
    if 'membership_type_id' not in user_columns:
        # La tabla membership_types ya existe: create_all() corre antes que esta función.
        db.session.execute(text(
            'ALTER TABLE users ADD COLUMN membership_type_id INTEGER REFERENCES membership_types(id)'
        ))
        db.session.commit()
    if 'members_can_use_all_branches' not in {col['name'] for col in inspector.get_columns('gym_settings')}:
        db.session.execute(text('ALTER TABLE gym_settings ADD COLUMN members_can_use_all_branches BOOLEAN DEFAULT FALSE'))
        db.session.commit()
    if 'cash_per_branch' not in {col['name'] for col in inspector.get_columns('gym_settings')}:
        db.session.execute(text('ALTER TABLE gym_settings ADD COLUMN cash_per_branch BOOLEAN DEFAULT FALSE'))
        db.session.commit()
    for branch_table in ('users', 'class_sessions', 'class_recurrence_rules'):
        if 'branch_id' not in {col['name'] for col in inspector.get_columns(branch_table)}:
            db.session.execute(text(f'ALTER TABLE {branch_table} ADD COLUMN branch_id INTEGER REFERENCES branches(id)'))
            db.session.commit()
    db.session.execute(text(
        'CREATE UNIQUE INDEX IF NOT EXISTS uq_branches_gym_name ON branches (gym_settings_id, lower(name)) WHERE is_active'
    ))
    db.session.commit()
    for booking_table in ('class_bookings', 'public_class_bookings'):
        if 'credit_source' not in {col['name'] for col in inspector.get_columns(booking_table)}:
            db.session.execute(text(f'ALTER TABLE {booking_table} ADD COLUMN credit_source VARCHAR(30)'))
            db.session.commit()
        if 'attended' not in {col['name'] for col in inspector.get_columns(booking_table)}:
            db.session.execute(text(f'ALTER TABLE {booking_table} ADD COLUMN attended BOOLEAN'))
            db.session.commit()
    # Nombre de abono único por gimnasio, sin distinguir mayúsculas.
    db.session.execute(text(
        'CREATE UNIQUE INDEX IF NOT EXISTS uq_membership_types_gym_name '
        'ON membership_types (gym_settings_id, lower(name))'
    ))
    db.session.commit()
    if db.engine.dialect.name == 'postgresql':
        email_column = next((col for col in inspector.get_columns('users') if col['name'] == 'email'), None)
        if email_column and not email_column.get('nullable', True):
            db.session.execute(text('ALTER TABLE users ALTER COLUMN email DROP NOT NULL'))
            db.session.commit()
    # Un DNI no puede repetirse dentro del mismo gimnasio.
    db.session.execute(text(
        'CREATE UNIQUE INDEX IF NOT EXISTS uq_users_gym_dni '
        'ON users (gym_settings_id, dni) WHERE dni IS NOT NULL'
    ))
    db.session.commit()

    gym_settings_columns = {col['name'] for col in inspector.get_columns('gym_settings')}
    if 'cancel_without_penalty_hours' not in gym_settings_columns:
        db.session.execute(text('ALTER TABLE gym_settings ADD COLUMN cancel_without_penalty_hours INTEGER DEFAULT 1'))
        db.session.commit()

    class_session_columns = {col['name'] for col in inspector.get_columns('class_sessions')}
    if 'gym_settings_id' not in class_session_columns:
        db.session.execute(text('ALTER TABLE class_sessions ADD COLUMN gym_settings_id INTEGER'))
        db.session.commit()
    if 'is_active' not in class_session_columns:
        db.session.execute(text('ALTER TABLE class_sessions ADD COLUMN is_active BOOLEAN DEFAULT TRUE'))
        db.session.commit()
    if 'recurrence_id' not in class_session_columns:
        db.session.execute(text('ALTER TABLE class_sessions ADD COLUMN recurrence_id INTEGER'))
        db.session.commit()

    # Backfill is_active for older rows.
    db.session.execute(text('UPDATE class_sessions SET is_active = TRUE WHERE is_active IS NULL'))
    db.session.commit()

    public_booking_columns = {col['name'] for col in inspector.get_columns('public_class_bookings')}
    if 'waitlist_position' not in public_booking_columns:
        db.session.execute(text('ALTER TABLE public_class_bookings ADD COLUMN waitlist_position INTEGER'))
        db.session.commit()
    if 'gym_settings_id' not in public_booking_columns:
        db.session.execute(text('ALTER TABLE public_class_bookings ADD COLUMN gym_settings_id INTEGER'))
        db.session.commit()

    db.session.execute(text('''
        UPDATE class_sessions cs
        SET gym_settings_id = gs.id
        FROM gym_settings gs
        WHERE cs.gym_settings_id IS NULL AND gs.admin_id = cs.created_by
    '''))
    db.session.execute(text('''
        UPDATE public_class_bookings pb
        SET gym_settings_id = cs.gym_settings_id
        FROM class_sessions cs
        WHERE pb.gym_settings_id IS NULL
          AND pb.session_id IS NOT NULL
          AND pb.session_id = cs.id
    '''))
    db.session.execute(text('''
        UPDATE users
        SET class_credits_total = COALESCE(class_credits, 0)
        WHERE class_credits_total IS NULL OR class_credits_total = 0
    '''))
    db.session.commit()


def get_gym_settings_for_user(user):
    if not user:
        return None
    if user.role == 'admin':
        settings = GymSettings.query.filter_by(admin_id=user.id).first()
        if settings:
            return settings
    if user.gym_settings_id:
        return GymSettings.query.get(user.gym_settings_id)
    return None


def get_gym_settings_for_subdomain(subdomain):
    if not subdomain:
        return None
    return GymSettings.query.filter_by(gym_subdomain=subdomain).first()


def upcoming_contracts(user):
    return (MembershipContract.query.filter_by(user_id=user.id, status='upcoming')
            .populate_existing().order_by(MembershipContract.starts_on.asc()).all())


def current_contract(user):
    return MembershipContract.query.filter_by(user_id=user.id, status='current').first()


def start_contract(user, contract, closing_status='finished'):
    """Pone en curso un contrato: sus fechas y clases pasan a ser las del socio."""
    today = local_now().date()
    carried = 0
    if closing_status == 'finished' and (not user.class_credits_until or user.class_credits_until >= today):
        # Clases de recuperación que dio el profesor y todavía no vencieron.
        carried = max(int(user.class_credits or 0), 0)
    MembershipContract.query.filter_by(user_id=user.id, status='current').update(
        {MembershipContract.status: closing_status}, synchronize_session='fetch')
    contract.status = 'current'
    user.membership_type_id = contract.membership_type_id
    user.plan = contract.name
    user.plan_end_date = contract.ends_on
    user.plan_status = 'inactive' if contract.ends_on < today else 'active'
    user.class_credits = (contract.credits_left or 0) + carried
    user.class_credits_total = (contract.credits_total or 0) + carried
    user.class_credits_from = min(contract.starts_on, today) if carried else contract.starts_on
    user.class_credits_until = contract.ends_on


def start_due_contracts(user):
    """Si ya empezó una renovación, la pone en curso. Un abono congelado no avanza."""
    today = local_now().date()
    if not user.id or user.plan_status == 'frozen':
        return
    due = MembershipContract.query.filter(
        MembershipContract.user_id == user.id,
        MembershipContract.status == 'upcoming',
        MembershipContract.starts_on <= today,
    )
    if not due.first():
        return
    lock_for_booking(User, user.id)
    for contract in due.populate_existing().order_by(MembershipContract.starts_on.asc()).all():
        start_contract(user, contract)


def move_plan_end(user, new_end):
    """Cambia el vencimiento del contrato en curso y corre las renovaciones que quedarían superpuestas."""
    if user.class_credits_until and user.class_credits_until == user.plan_end_date:
        user.class_credits_until = new_end
    user.plan_end_date = new_end
    if not new_end:
        return
    contract = current_contract(user)
    if contract:
        contract.ends_on = new_end
    pending = upcoming_contracts(user)
    if pending and pending[0].starts_on <= new_end:
        shift = new_end + timedelta(days=1) - pending[0].starts_on
        for item in pending:
            item.starts_on += shift
            item.ends_on += shift


def normalize_user_class_credits(user, check_contracts=True):
    if not user:
        return 0
    if check_contracts:
        start_due_contracts(user)

    credits = max(int(user.class_credits or 0), 0)
    total = max(int(user.class_credits_total or 0), 0)
    if total < credits:
        total = credits
    user.class_credits_total = total
    today = local_now().date()
    if user.plan_status == 'active' and user.plan_end_date and user.plan_end_date < today:
        user.plan_status = 'inactive'

    if user.class_credits_until and today > user.class_credits_until:
        user.class_credits = 0
        return 0

    if user.class_credits_from and today < user.class_credits_from:
        return 0

    user.class_credits = credits
    return credits


def user_has_unlimited_classes(user, today=None):
    """True si el contrato en curso es libre (sin tope de clases) y cubre esa fecha."""
    if not user or not user.membership_type_id or user.plan_status != 'active':
        return False
    today = today or local_now().date()
    if user.plan_end_date and today > user.plan_end_date:
        return False
    if user.class_credits_from and today < user.class_credits_from:
        return False
    contract = current_contract(user)
    if contract:
        return contract.credits_total is None
    membership_type = db.session.get(MembershipType, user.membership_type_id)
    return bool(membership_type and membership_type.class_credits is None)


def find_booking_credit(user, class_date):
    """Devuelve (error, origen, renovación): con qué contrato se paga una clase en esa fecha."""
    normalize_user_class_credits(user)
    pending = upcoming_contracts(user)
    renewal = next((c for c in pending if c.starts_on <= class_date <= c.ends_on), None)
    if renewal and user.plan_status != 'frozen':
        if renewal.credits_total is None:
            return None, 'free', None
        if (renewal.credits_left or 0) > 0:
            return None, f'contract:{renewal.id}', renewal

    unlimited = user_has_unlimited_classes(user, class_date)
    error = booking_error(
        class_date,
        plan_status=user.plan_status,
        plan_end=user.plan_end_date,
        credits=int(user.class_credits or 0),
        credits_from=user.class_credits_from,
        credits_until=user.class_credits_until,
        unlimited=unlimited,
    )
    if not error:
        return None, 'free' if unlimited else 'current', None
    if user.plan_status != 'frozen':
        if renewal:
            error = 'Ya usaste todas las clases del abono que cubre esa fecha.'
        elif pending and class_date > pending[-1].ends_on:
            error = (f'Tu abono vence el {pending[-1].ends_on.strftime("%d/%m/%Y")}: '
                     'no podés reservar clases posteriores a esa fecha.')
    return error, None, None


def get_booking_error(user, class_date):
    """Motivo por el que el socio no puede reservar una clase en class_date, o None."""
    return find_booking_credit(user, class_date)[0]


def consume_user_class_credit(user, class_date):
    """Descuenta la clase. Devuelve (error, origen); el origen se guarda en la reserva para devolverla."""
    error, source, renewal = find_booking_credit(user, class_date)
    if error:
        return error, None
    if renewal:
        renewal.credits_left -= 1
    elif source == 'current':
        user.class_credits = int(user.class_credits or 0) - 1
    return None, source


def refund_user_class_credit(user, class_date, source=None):
    """Devuelve la clase al contrato que la pagó. Retorna False si no hay a dónde devolverla (libre o vencido)."""
    normalize_user_class_credits(user)
    if source == 'free' or (source is None and user_has_unlimited_classes(user, class_date)):
        return False
    if source and source.startswith('contract:'):
        contract = db.session.get(MembershipContract, int(source.split(':', 1)[1]))
        if contract and contract.status == 'upcoming':
            contract.credits_left = (contract.credits_left or 0) + 1
            return True
        if not contract or contract.status != 'current':
            return False
    if user.class_credits_until and local_now().date() > user.class_credits_until:
        return False
    user.class_credits = max(int(user.class_credits or 0), 0) + 1
    return True


def active_branches(gym_settings_id):
    return Branch.query.filter_by(gym_settings_id=gym_settings_id, is_active=True).order_by(Branch.name.asc()).all()


def resolve_branch_id(gym_settings_id, raw_value):
    """Valida la sucursal elegida. Devuelve (id, error); si el gimnasio tiene sucursales es obligatoria."""
    branches = active_branches(gym_settings_id)
    if raw_value in (None, ''):
        return None, 'Elegí la sucursal' if branches else None
    branch = next((b for b in branches if str(b.id) == str(raw_value)), None)
    return (branch.id, None) if branch else (None, 'Sucursal inválida')


def visible_branch_filter(user, gym_settings):
    """Condición SQL con las clases que le corresponden a un alumno, o None si puede ver todas."""
    if not gym_settings or gym_settings.members_can_use_all_branches or not active_branches(gym_settings.id):
        return None
    # Las clases sin sucursal (cargadas antes de crear las sucursales) son comunes a todos.
    if not user.branch_id:
        return ClassSession.branch_id.is_(None)
    return db.or_(ClassSession.branch_id.is_(None), ClassSession.branch_id == user.branch_id)


def staff_branch_id(user, gym_settings):
    """Sucursal a la que está limitada recepción, o None si ve todo el gimnasio."""
    if not user or user.role != STAFF_ROLE or not user.branch_id or not gym_settings:
        return None
    return user.branch_id if active_branches(gym_settings.id) else None


def staff_sees_branch(user, gym_settings, branch_id):
    """Recepción limitada a una sucursal ve lo de su sucursal y lo que todavía no tiene sucursal."""
    limit = staff_branch_id(user, gym_settings)
    return limit is None or branch_id is None or branch_id == limit


def get_branch_error(user, session):
    """Motivo por el que el alumno no puede usar la sucursal de esa clase, o None."""
    user_gym = get_gym_settings_for_user(user)
    if not session or not user_gym or session.gym_settings_id != user_gym.id:
        return 'Esa clase no es de tu gimnasio.'
    if not session.branch_id or session.branch_id == user.branch_id:
        return None
    if user_gym.members_can_use_all_branches:
        return None
    if not user.branch_id:
        return 'Todavía no tenés sucursal asignada: pedísela al gimnasio para poder reservar.'
    return 'Esa clase es de otra sucursal.'


def lock_for_booking(model, row_id):
    """Relee la fila bloqueándola: dos reservas simultáneas no pueden usar el mismo lugar o crédito."""
    return model.query.filter_by(id=row_id).populate_existing().with_for_update().first()


def confirmed_bookings_count(session_id):
    return (ClassBooking.query.filter_by(session_id=session_id, status='confirmed').count()
            + PublicClassBooking.query.filter_by(session_id=session_id, status='confirmed').count())


def should_refund_credit_on_cancel(session):
    if not session or not session.starts_at:
        return False

    settings = GymSettings.query.get(session.gym_settings_id) if session.gym_settings_id else None
    allowed_hours = 1
    if settings and settings.cancel_without_penalty_hours is not None:
        allowed_hours = max(int(settings.cancel_without_penalty_hours), 0)

    return can_cancel_without_penalty(session.starts_at, local_now(), allowed_hours)


def find_session_booking(session_id, user):
    """Reserva del alumno en la clase, venga de la app o de la computadora (son dos tablas)."""
    booking = ClassBooking.query.filter_by(session_id=session_id, user_id=user.id).populate_existing().first()
    if not booking and user.email:
        booking = PublicClassBooking.query.filter_by(
            session_id=session_id, client_email=user.email).populate_existing().first()
    return booking


def get_booking_member(booking):
    """Alumno dueño de la reserva, bloqueado para tocarle las clases. None si la reserva no es de un usuario."""
    if isinstance(booking, ClassBooking):
        return lock_for_booking(User, booking.user_id)
    user_id = db.session.query(User.id).filter(User.email == booking.client_email).scalar()
    return lock_for_booking(User, user_id) if user_id else None


def release_session_bookings(session):
    """El gimnasio suspende la clase: borra las reservas y devuelve las clases. Retorna los alumnos a avisar."""
    session = lock_for_booking(ClassSession, session.id)
    bookings = [b for model in (ClassBooking, PublicClassBooking)
                for b in model.query.filter_by(session_id=session.id).order_by(model.id).all()]
    affected = []
    for booking in bookings:
        member = get_booking_member(booking)
        refunded = False
        if member and booking.status == 'confirmed':
            refunded = refund_user_class_credit(member, session.starts_at.date(), booking.credit_source)
        if member and booking.status == 'confirmed' and session.starts_at <= local_now() + timedelta(days=7):
            gym_settings = db.session.get(GymSettings, session.gym_settings_id)
            branch = db.session.get(Branch, session.branch_id) if session.branch_id else None
            queue_push([member.id], recovery_rules.suspended_message(
                session.class_type, session.starts_at, local_now().date(), refunded, branch.name if branch else None),
                url=gym_app_url(gym_settings, 'ver=turnos'), tag=f'session-{session.id}')
        affected.append({
            'member_id': member.id if member else None,
            'name': f"{member.name} {member.last_name or ''}".strip() if member else booking.client_name,
            'phone': member.phone if member else booking.client_phone,
            'starts_at': session.starts_at.isoformat(),
            'credit_refunded': refunded,
        })
        db.session.delete(booking)
    db.session.flush()
    return affected


def relink_public_bookings(member, old_email):
    """Las reservas de la app se vinculan por email: si el gimnasio lo cambia, tienen que seguir al alumno."""
    for booking in PublicClassBooking.query.filter_by(client_email=old_email).all():
        if member.email:
            booking.client_email = member.email
        elif booking.session_id:
            if not ClassBooking.query.filter_by(session_id=booking.session_id, user_id=member.id).first():
                db.session.add(ClassBooking(
                    session_id=booking.session_id, user_id=member.id, status=booking.status,
                    waitlist_position=booking.waitlist_position, credit_source=booking.credit_source,
                    created_at=booking.created_at))
            db.session.delete(booking)


def refresh_class_credits(users):
    """Pone al día clases y contratos de una lista, consultando contratos solo de quien tiene uno por empezar."""
    with_due_contract = {row.user_id for row in MembershipContract.query.with_entities(MembershipContract.user_id).filter(
        MembershipContract.status == 'upcoming', MembershipContract.starts_on <= local_now().date())}
    for user in users:
        normalize_user_class_credits(user, check_contracts=user.id in with_due_contract)


# --- Cobros y caja ---

def money(value):
    return float(value or 0)


def contracts_paid(contract_ids):
    """Total cobrado (sin anulados) por contrato."""
    if not contract_ids:
        return {}
    rows = (db.session.query(Payment.contract_id, db.func.sum(Payment.amount))
            .filter(Payment.contract_id.in_(contract_ids), Payment.voided_at.is_(None), Payment.kind == 'payment')
            .group_by(Payment.contract_id).all())
    return {contract_id: total for contract_id, total in rows}


def contract_money(contract, paid):
    total_paid = paid.get(contract.id, 0)
    return {'price': money(contract.price), 'paid': money(total_paid),
            'balance': money(contract_balance(contract.price, total_paid))}


def payment_names(payments):
    """Nombres de alumnos, contratos, sucursales y usuarios que aparecen en una lista de movimientos."""
    user_ids = {p.user_id for p in payments} | {p.created_by for p in payments} | {p.voided_by for p in payments}
    contract_ids = {p.contract_id for p in payments if p.contract_id}
    branch_ids = {p.branch_id for p in payments if p.branch_id}
    users = {u.id: f"{u.name} {u.last_name or ''}".strip() for u in User.query.filter(User.id.in_(user_ids - {None}))} if user_ids else {}
    return {
        'users': users,
        'contracts': {c.id: c.name for c in MembershipContract.query.filter(MembershipContract.id.in_(contract_ids))} if contract_ids else {},
        'branches': {b.id: b.name for b in Branch.query.filter(Branch.id.in_(branch_ids))} if branch_ids else {},
    }


def serialize_payment(payment, names):
    return {
        'id': payment.id,
        'kind': payment.kind,
        'method': payment.method,
        'amount': money(payment.amount),
        'description': payment.description,
        'paid_on': payment.paid_on.isoformat(),
        'recorded_at': payment.recorded_at.isoformat() if payment.recorded_at else None,
        'member_id': payment.user_id,
        'member_name': names['users'].get(payment.user_id),
        'contract_id': payment.contract_id,
        'contract_name': names['contracts'].get(payment.contract_id),
        'branch_id': payment.branch_id,
        'branch_name': names['branches'].get(payment.branch_id),
        'created_by': payment.created_by,
        'created_by_name': names['users'].get(payment.created_by),
        'voided': payment.voided_at is not None,
        'void_reason': payment.void_reason,
        'voided_by_name': names['users'].get(payment.voided_by),
    }


def cash_scope(gym_settings, branch_id):
    """Sucursal de la caja: la de la sucursal si el gimnasio separa cajas, si no una sola (None)."""
    return branch_id if gym_settings.cash_per_branch and active_branches(gym_settings.id) else None


def find_cash_closure(gym_settings, day, branch_id):
    return CashClosure.query.filter_by(
        gym_settings_id=gym_settings.id, day=day, branch_id=cash_scope(gym_settings, branch_id)).first()


def resolve_payment_branch(gym_settings, member, raw_branch):
    """Sucursal donde entra la plata: la elegida o la del alumno. Devuelve (id, error)."""
    if not active_branches(gym_settings.id):
        return None, None
    if raw_branch not in (None, ''):
        return resolve_branch_id(gym_settings.id, raw_branch)
    branch_id = member.branch_id if member else None
    if not branch_id and gym_settings.cash_per_branch:
        return None, 'Elegí la sucursal de la caja.'
    return branch_id, None


def add_payment(admin_user, gym_settings, values, member=None, contract=None, raw_branch=None):
    """Registra el movimiento si la caja de ese día está abierta. Devuelve (pago, error)."""
    limit = staff_branch_id(admin_user, gym_settings)
    if limit:
        # Recepción limitada a una sucursal mueve plata solo en la suya.
        if raw_branch not in (None, '') and str(raw_branch) != str(limit):
            return None, build_error_response('Solo podés registrar movimientos en tu sucursal', 403, 'forbidden')
        raw_branch = limit
    branch_id, branch_error = resolve_payment_branch(gym_settings, member, raw_branch)
    if branch_error:
        return None, build_error_response(branch_error, 400, 'validation_error')
    # Bloquea el gimnasio: un cierre de caja simultáneo no puede dejar afuera este movimiento.
    lock_for_booking(GymSettings, gym_settings.id)
    if find_cash_closure(gym_settings, values['paid_on'], branch_id):
        return None, build_error_response(
            f'La caja del {values["paid_on"].strftime("%d/%m/%Y")} ya está cerrada', 409, 'cash_closed')
    payment = Payment(
        gym_settings_id=gym_settings.id, branch_id=branch_id, user_id=member.id if member else None,
        contract_id=contract.id if contract else None, kind=values['kind'], method=values['method'],
        amount=values['amount'], description=values['description'], paid_on=values['paid_on'],
        recorded_at=local_now(), created_by=admin_user.id,
    )
    db.session.add(payment)
    db.session.flush()
    create_audit_log('payment_recorded', 'payment', entity_id=payment.id, actor_user_id=admin_user.id,
                     detail=f'kind={payment.kind};method={payment.method};amount={payment.amount};'
                            f'user_id={payment.user_id};contract_id={payment.contract_id};paid_on={payment.paid_on}')
    return payment, None


def payment_fields_error(errors):
    return jsonify({
        'success': False, 'error': 'Revisá los datos del cobro', 'code': 'validation_error', 'fields': errors,
        'correlation_id': getattr(g, 'correlation_id', None),
    }), 400


def resequence_public_waitlist(session_id):
    waiting = PublicClassBooking.query.filter_by(session_id=session_id, status='waitlist').order_by(PublicClassBooking.waitlist_position.asc(), PublicClassBooking.created_at.asc()).all()
    for index, item in enumerate(waiting, start=1):
        item.waitlist_position = index


def promote_next_waitlist_for_session(session_id):
    """Confirma al primero de la lista que pueda usar el lugar y le descuenta la clase.

    Quien ya no puede reservar (sin clases, abono vencido o congelado) se saltea y sigue en espera.
    """
    # El bloqueo evita que dos cancelaciones simultáneas confirmen (y cobren) dos veces a la misma persona.
    session = lock_for_booking(ClassSession, session_id)
    if not session or not session.starts_at or session.starts_at <= local_now() or session.is_active is False:
        return None
    if confirmed_bookings_count(session_id) >= session.capacity:
        return None

    waiting = [('member', b) for b in ClassBooking.query.filter_by(session_id=session_id, status='waitlist').all()]
    waiting += [('public', b) for b in PublicClassBooking.query.filter_by(session_id=session_id, status='waitlist').all()]
    waiting.sort(key=lambda item: (item[1].created_at or datetime.min, item[1].id))

    for kind, booking in waiting:
        if kind == 'member':
            user_id = booking.user_id
        else:
            user_id = db.session.query(User.id).filter(User.email == booking.client_email).scalar()
        user = lock_for_booking(User, user_id) if user_id else None
        if not user or get_branch_error(user, session):
            continue
        error, source = consume_user_class_credit(user, session.starts_at.date())
        if error:
            continue
        booking.credit_source = source

        booking.status = 'confirmed'
        booking.waitlist_position = None
        resequence_public_waitlist(session_id)
        remaining = ClassBooking.query.filter_by(session_id=session_id, status='waitlist').order_by(ClassBooking.waitlist_position.asc()).all()
        for index, wait_item in enumerate(remaining, start=1):
            wait_item.waitlist_position = index
        return {'type': kind, 'id': booking.id, 'user_id': user.id}
    return None


# --- Notificaciones de la app (Web Push) y recuperar clases ---
# Lo que se avisa durante un pedido se junta en g.push_queue y sale después de responder, en otro hilo:
# así una notificación lenta o caída nunca frena ni rompe una reserva o una cancelación.

VAPID_SUBJECT = os.getenv('VAPID_SUBJECT', 'https://alma.net.ar')
_vapid_keys = None


def get_vapid_keys():
    """(pública, privada). Del entorno, o creadas una sola vez y guardadas en la base."""
    global _vapid_keys
    if _vapid_keys:
        return _vapid_keys
    public, private = os.getenv('VAPID_PUBLIC_KEY'), os.getenv('VAPID_PRIVATE_KEY')
    if not (public and private):
        row = db.session.get(PushKeys, 1)
        if not row:
            public, private = push_service.generate_vapid_keys()
            try:
                db.session.add(PushKeys(id=1, public_key=public, private_key=private))
                db.session.commit()
            except IntegrityError:  # Otro proceso las creó al mismo tiempo: valen las suyas.
                db.session.rollback()
            row = db.session.get(PushKeys, 1)
        public, private = row.public_key, row.private_key
    _vapid_keys = (public, private)
    return _vapid_keys


def gym_app_url(gym_settings, query=''):
    """Ruta (siempre dentro del sitio) de la página del gimnasio, para abrir al tocar una notificación."""
    slug = (gym_settings.gym_subdomain or '') if gym_settings else ''
    base = f'/{slug}' if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', slug) else '/'
    return f'{base}?{query}' if query else base


def queue_push(user_ids, message, url=None, tag=None):
    """Deja una notificación para mandar cuando termine el pedido (solo si terminó bien)."""
    user_ids = {uid for uid in user_ids if uid}
    if not user_ids:
        return
    if not hasattr(g, 'push_queue'):
        g.push_queue = []
    g.push_queue.append({'user_ids': user_ids, 'payload': push_service.build_payload(message, url, tag)})


def _push_jobs(queue):
    user_ids = {uid for item in queue for uid in item['user_ids']}
    subscriptions = PushSubscription.query.filter(PushSubscription.user_id.in_(user_ids)).all() if user_ids else []
    return [({'id': sub.id, 'endpoint': sub.endpoint, 'p256dh': sub.p256dh, 'auth': sub.auth}, item['payload'])
            for item in queue for sub in subscriptions if sub.user_id in item['user_ids']]


def _deliver_push(jobs, private_key):
    """Manda y limpia: borra las suscripciones que el celular ya no tiene (desinstaló o quitó el permiso)."""
    gone, delivered = set(), set()
    for subscription, payload in jobs:
        status = push_service.send(subscription, payload, private_key, VAPID_SUBJECT)
        if status in push_service.GONE_STATUSES:
            gone.add(subscription['id'])
        elif 200 <= status < 300:
            delivered.add(subscription['id'])
    if not gone and not delivered:
        return len(delivered)
    with app.app_context():
        try:
            if gone:
                PushSubscription.query.filter(PushSubscription.id.in_(gone)).delete(synchronize_session=False)
            if delivered:
                PushSubscription.query.filter(PushSubscription.id.in_(delivered)).update(
                    {'last_sent_at': datetime.utcnow()}, synchronize_session=False)
            db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception('No se pudo actualizar las suscripciones de push')
        finally:
            db.session.remove()
    return len(delivered)


def send_push_now(user_ids, message, url=None, tag=None):
    """Envío inmediato, para procesos sin pedido (el worker). Devuelve cuántos celulares la recibieron."""
    jobs = _push_jobs([{'user_ids': set(user_ids), 'payload': push_service.build_payload(message, url, tag)}])
    return _deliver_push(jobs, get_vapid_keys()[1]) if jobs else 0


@app.after_request
def flush_push_queue(response):
    queue = getattr(g, 'push_queue', None)
    if not queue:
        return response
    g.push_queue = []
    if response.status_code >= 400:
        return response
    try:
        jobs = _push_jobs(queue)
        if jobs:
            threading.Thread(target=_deliver_push, args=(jobs, get_vapid_keys()[1]), daemon=True).start()
    except Exception:
        logger.exception('No se pudieron preparar las notificaciones')
    return response


def claim_notice(user_id, kind, ref):
    """True si es la primera vez que se le da este aviso a esta persona (queda registrado)."""
    try:
        with db.session.begin_nested():
            db.session.add(PushNotice(user_id=user_id, kind=kind, ref=str(ref)[:60]))
        return True
    except IntegrityError:
        return False


def spot_candidates(session, gym_settings, require_push=False, limit=recovery_rules.OFFER_LIMIT, today=None, branch_limit=None):
    """A quién conviene ofrecerle un lugar de esta clase: puede reservarla y no está anotado.

    Con require_push (aviso automático) solo cuenta quien tiene la app con avisos y respeta el tope diario.
    """
    now = local_now()
    today = today or now.date()
    class_date = session.starts_at.date()
    query = User.query.filter(
        User.gym_settings_id == gym_settings.id, User.role == 'cliente', User.plan_status == 'active',
        db.or_(User.app_access_enabled.is_(True), User.app_access_enabled.is_(None)),
        db.or_(User.plan_end_date.is_(None), User.plan_end_date >= class_date))
    if require_push:
        query = query.filter(User.id.in_(db.session.query(PushSubscription.user_id)))
    if session.branch_id and not gym_settings.members_can_use_all_branches:
        query = query.filter(User.branch_id == session.branch_id)
    if branch_limit:  # Recepción de una sucursal solo ve a los alumnos de esa sucursal (y a los sin asignar).
        query = query.filter(db.or_(User.branch_id == branch_limit, User.branch_id.is_(None)))
    members = query.all()
    if not members:
        return []

    taken = {row[0] for row in db.session.query(ClassBooking.user_id).filter_by(session_id=session.id)}
    taken_emails = {row[0] for row in db.session.query(PublicClassBooking.client_email).filter_by(session_id=session.id)}
    skip, offered_today = set(), {}
    if require_push:
        recent = PushNotice.query.filter(PushNotice.kind == 'spot',
                                         PushNotice.created_at >= datetime.utcnow() - timedelta(hours=24)).all()
        for notice in recent:
            offered_today[notice.user_id] = offered_today.get(notice.user_id, 0) + 1
            if notice.ref == str(session.id):
                skip.add(notice.user_id)

    # Quién suele venir a este mismo horario (mismo día de la semana, hora y sucursal) en las últimas semanas.
    past = ClassSession.query.with_entities(ClassSession.id, ClassSession.starts_at).filter(
        ClassSession.gym_settings_id == gym_settings.id, ClassSession.branch_id == session.branch_id,
        ClassSession.starts_at >= session.starts_at - timedelta(weeks=recovery_rules.USUAL_WEEKS),
        ClassSession.starts_at < now).all()
    slot_ids = [row.id for row in past if recovery_rules.same_slot(row.starts_at, session.starts_at)]
    usual = {}
    if slot_ids:
        for (user_id,) in db.session.query(ClassBooking.user_id).filter(
                ClassBooking.session_id.in_(slot_ids), ClassBooking.status == 'confirmed'):
            usual[user_id] = usual.get(user_id, 0) + 1
        by_email = {m.email: m.id for m in members if m.email}
        for (email,) in db.session.query(PublicClassBooking.client_email).filter(
                PublicClassBooking.session_id.in_(slot_ids), PublicClassBooking.status == 'confirmed'):
            if email in by_email:
                usual[by_email[email]] = usual.get(by_email[email], 0) + 1

    candidates = []
    for member in members:
        if member.id in taken or (member.email and member.email in taken_emails) or member.id in skip:
            continue
        if offered_today.get(member.id, 0) >= recovery_rules.DAILY_OFFER_CAP:
            continue
        if get_branch_error(member, session) or get_booking_error(member, class_date):
            continue
        unlimited = user_has_unlimited_classes(member, class_date)
        until = member.class_credits_until or member.plan_end_date
        candidates.append({
            'user_id': member.id,
            'member': member,
            'usual': usual.get(member.id, 0),
            'classes_left': None if unlimited else int(member.class_credits or 0),
            'days_left': (until - today).days if until else 0,
        })
    return recovery_rules.rank_spot_candidates(candidates, limit)


def notify_spot_freed(session, promoted, freed_by=None):
    """Se liberó un lugar: avisa a quien entró de la lista de espera, o se lo ofrece a quien le sirve
    (nunca a quien lo acaba de dejar)."""
    if not session or not session.gym_settings_id:
        return
    try:
        with db.session.begin_nested():
            gym_settings = db.session.get(GymSettings, session.gym_settings_id)
            today = local_now().date()
            branch = db.session.get(Branch, session.branch_id) if session.branch_id else None
            branch_name = branch.name if branch else None
            if promoted:
                queue_push([promoted.get('user_id')],
                           recovery_rules.promoted_message(session.class_type, session.starts_at, today, branch_name),
                           url=gym_app_url(gym_settings, 'ver=turnos'), tag=f'session-{session.id}')
                return
            if (not recovery_rules.should_offer_spot(session.starts_at, local_now())
                    or session.is_active is False or confirmed_bookings_count(session.id) >= session.capacity):
                return
            chosen = [c['user_id'] for c in spot_candidates(session, gym_settings, require_push=True, today=today)
                      if c['user_id'] != freed_by and claim_notice(c['user_id'], 'spot', session.id)]
            queue_push(chosen, recovery_rules.spot_offer_message(session.class_type, session.starts_at, today, branch_name),
                       url=gym_app_url(gym_settings, f'clase={session.id}'), tag=f'spot-{session.id}')
    except Exception:  # El aviso es un extra: nunca debe impedir la cancelación.
        logger.exception('No se pudo avisar el lugar libre de la clase %s', session.id)


def _short_name(name, last_name=None):
    """«Ana P.»: alcanza para reconocerla y ocupa poco."""
    first = ' '.join(str(name or '').split()) or 'Alumna'
    initial = str(last_name or '').strip()[:1]
    return f'{first} {initial.upper()}.' if initial else first


def build_morning_summary(user, gym, now):
    """Resumen del día para el estudio (admin o recepción, con su sucursal). Los textos los arma morning.py."""
    today = now.date()
    start = datetime.combine(today, datetime.min.time())
    sessions = [s for s in ClassSession.query.filter(
        ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= start, ClassSession.starts_at < start + timedelta(days=1)
    ).order_by(ClassSession.starts_at, ClassSession.id).all() if staff_sees_branch(user, gym, s.branch_id)]
    ids = [s.id for s in sessions] or [0]
    counts = {}
    for model in (ClassBooking, PublicClassBooking):
        for session_id, status, count in (db.session.query(model.session_id, model.status, db.func.count(model.id))
                                          .filter(model.session_id.in_(ids), model.status.in_(('confirmed', 'waitlist')))
                                          .group_by(model.session_id, model.status)):
            counts[(session_id, status)] = counts.get((session_id, status), 0) + count
    times = {s.id: s.starts_at for s in sessions}

    # Quién viene hoy (las dos tablas de reservas), con su primera clase del día.
    people = {}
    def add(key, member, name, session_id):
        if key not in people or times[session_id] < people[key]['at']:
            people[key] = {'member': member, 'name': name, 'at': times[session_id]}
    rows = db.session.query(ClassBooking.user_id, ClassBooking.session_id).filter(
        ClassBooking.session_id.in_(ids), ClassBooking.status == 'confirmed').all()
    members = {m.id: m for m in User.query.filter(User.id.in_([r[0] for r in rows] or [0]))}
    for user_id, session_id in rows:
        member = members.get(user_id)
        add(('u', user_id), member, _short_name(member.name, member.last_name) if member else 'Alumna', session_id)
    public_rows = db.session.query(PublicClassBooking.client_email, PublicClassBooking.client_name,
                                   PublicClassBooking.session_id).filter(
        PublicClassBooking.session_id.in_(ids), PublicClassBooking.status == 'confirmed').all()
    emails = {str(r[0] or '').strip().lower() for r in public_rows if r[0]}
    by_email = {m.email.lower(): m for m in User.query.filter(
        User.gym_settings_id == gym.id, db.func.lower(User.email).in_(emails or {''}))} if emails else {}
    for email, client_name, session_id in public_rows:
        member = by_email.get(str(email or '').strip().lower())
        key = ('u', member.id) if member else ('e', str(email or client_name or session_id).lower())
        add(key, member, _short_name(member.name, member.last_name) if member else _short_name(client_name), session_id)

    # Primera clase: sin reservas confirmadas antes de hoy y sin fecha de alta vieja (las importadas no cuentan).
    known_users = [p['member'].id for p in people.values() if p['member']]
    known_emails = {p['member'].email.lower() for p in people.values() if p['member'] and p['member'].email}
    known_emails |= {k[1] for k in people if k[0] == 'e'}
    before_users = {r[0] for r in db.session.query(ClassBooking.user_id).join(
        ClassSession, ClassSession.id == ClassBooking.session_id).filter(
        ClassBooking.user_id.in_(known_users or [0]), ClassBooking.status == 'confirmed',
        ClassSession.starts_at < start).distinct()}
    before_emails = {str(r[0]).lower() for r in db.session.query(PublicClassBooking.client_email).join(
        ClassSession, ClassSession.id == PublicClassBooking.session_id).filter(
        db.func.lower(PublicClassBooking.client_email).in_(known_emails or {''}),
        PublicClassBooking.status == 'confirmed', ClassSession.starts_at < start).distinct()}
    first_timers = []
    for key, person in people.items():
        member = person['member']
        email = (member.email or '').lower() if member else key[1]
        if (member and member.id in before_users) or (email and email in before_emails):
            continue
        if member and member.membership_start and member.membership_start < today - timedelta(days=14):
            continue
        first_timers.append({'name': person['name'], 'time': person['at'].strftime('%H:%M'), 'at': person['at']})

    # Para tener en cuenta en clase: lo que contó en «Primera visita».
    health = []
    member_people = {p['member'].id: p for p in people.values() if p['member']}
    for row in MemberIntake.query.filter(MemberIntake.user_id.in_(list(member_people) or [0])):
        info = intake_rules.summary(row.answers())
        conditions = [c for c, key in zip(info['conditions'], row.conditions or []) if key != 'ninguna']
        if conditions or info['notes']:
            person = member_people[row.user_id]
            health.append({'name': person['name'], 'time': person['at'].strftime('%H:%M'), 'at': person['at'],
                           'conditions': conditions or ['ver comentario'], 'careful': info['careful']})

    clients = User.query.filter(User.gym_settings_id == gym.id, User.role == 'cliente')
    limit = staff_branch_id(user, gym)
    if limit:
        clients = clients.filter(db.or_(User.branch_id == limit, User.branch_id.is_(None)))
    upcoming_birthdays = collect_birthdays(user, gym, today, days=7)['people']
    birthdays = [p['name'] for p in upcoming_birthdays if p['group'] == 'hoy']
    week_birthdays = [p for p in upcoming_birthdays if p['group'] in ('hoy', 'semana')]
    expiring = [{'name': _short_name(m.name, m.last_name), 'days_left': (m.plan_end_date - today).days}
                for m in clients.filter(User.plan_status == 'active', User.plan_end_date >= today,
                                        User.plan_end_date <= today + timedelta(days=morning_rules.EXPIRING_DAYS))
                .order_by(User.plan_end_date)]

    yesterday = [s.id for s in ClassSession.query.filter(
        ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= start - timedelta(days=1), ClassSession.starts_at < start)
        if staff_sees_branch(user, gym, s.branch_id)]
    with_bookings, marked = set(), set()
    for model in (ClassBooking, PublicClassBooking):
        for session_id, attended in db.session.query(model.session_id, model.attended).filter(
                model.session_id.in_(yesterday or [0]), model.status == 'confirmed'):
            with_bookings.add(session_id)
            if attended is not None:
                marked.add(session_id)

    holidays = []
    for holiday in StudioHoliday.query.filter(
            StudioHoliday.gym_settings_id == gym.id, StudioHoliday.date > today,
            StudioHoliday.date <= today + timedelta(days=7)).order_by(StudioHoliday.date):
        if staff_sees_branch(user, gym, holiday.branch_id):
            holidays.append({'date': holiday.date, 'name': holiday.name,
                             'suspended': ClassSession.query.filter_by(holiday_id=holiday.id).count()})

    data = {
        'user_name': user.name,
        'sessions': [{'time': s.starts_at.strftime('%H:%M'), 'capacity': s.capacity or 0,
                      'booked': counts.get((s.id, 'confirmed'), 0), 'waitlist': counts.get((s.id, 'waitlist'), 0),
                      'started': s.starts_at <= now} for s in sessions],
        'health': sorted(health, key=lambda h: h['at']),
        'first_timers': sorted(first_timers, key=lambda p: p['at']),
        'birthdays': birthdays,
        'birthday_week': birthday_rules.week_line(week_birthdays, today),
        'birthday_week_count': len(week_birthdays),
        'expiring': expiring,
        'unmarked_yesterday': len(with_bookings - marked),
        'holidays': holidays,
    }
    # Festejos: quién llegó ayer a 10, 25, 50... clases (para felicitarla en persona).
    came_yesterday = set()
    for uid, in db.session.query(ClassBooking.user_id).filter(ClassBooking.session_id.in_(yesterday or [0]),
                                                             ClassBooking.status == 'confirmed'):
        came_yesterday.add(uid)
    yesterday_emails = {str(e or '').strip().lower() for e, in db.session.query(PublicClassBooking.client_email).filter(
        PublicClassBooking.session_id.in_(yesterday or [0]), PublicClassBooking.status == 'confirmed')}
    if yesterday_emails:
        came_yesterday |= {u.id for u in User.query.filter(User.gym_settings_id == gym.id,
                                                           db.func.lower(User.email).in_(yesterday_emails))}
    milestone_people = User.query.filter(User.id.in_(came_yesterday or {0}), User.role == 'cliente').all()
    after = attended_counts(milestone_people, start)
    before = attended_counts(milestone_people, start - timedelta(days=1))
    milestones = []
    for person in milestone_people:
        reached = progress_rules.reached_milestone(before.get(person.id, 0), after.get(person.id, 0))
        if reached:
            milestones.append({'name': _short_name(person.name, person.last_name), 'count': reached})
    data['milestones'] = sorted(milestones, key=lambda m: -m['count'])
    drifting = collect_drifting(user, gym, now)
    data['drifting'] = {'pending': sum(1 for i in drifting['items'] if not i['contacted']), 'back': drifting['back']}
    return morning_rules.build_summary(data, today)


FOLLOWUP_CHANNELS = {'whatsapp': 'WhatsApp', 'llamada': 'Llamada', 'en_persona': 'En persona', 'otro': 'Otro'}
FOLLOWUP_BACK_DAYS = 30
FOLLOWUP_KINDS = ('drift', 'birthday')


def collect_birthdays(user, gym, today, days=birthday_rules.AHEAD_DAYS):
    """Cumpleaños de hoy a `days` días (alumnas del gimnasio, con la sucursal de recepción), con el saludo sugerido
    y si ya la saludaron. También cuenta cuántas no tienen la fecha cargada."""
    clients = User.query.filter(User.gym_settings_id == gym.id, User.role == 'cliente')
    limit = staff_branch_id(user, gym)
    if limit:
        clients = clients.filter(db.or_(User.branch_id == limit, User.branch_id.is_(None)))
    members = clients.all()
    people = birthday_rules.upcoming([{'id': m.id, 'name': _short_name(m.name, m.last_name), 'birth_date': m.birth_date}
                                      for m in members], today, days)
    by_id = {m.id: m for m in members}
    ids = [p['id'] for p in people] or [0]
    greetings = {}
    since = datetime.utcnow() - timedelta(days=days + birthday_rules.GREETED_EARLY_DAYS + 2)
    for row in MemberFollowup.query.filter(MemberFollowup.gym_settings_id == gym.id, MemberFollowup.kind == 'birthday',
                                           MemberFollowup.user_id.in_(ids), MemberFollowup.created_at >= since
                                           ).order_by(MemberFollowup.created_at):
        greetings.setdefault(row.user_id, []).append(row)
    authors = {u.id: u.name for u in User.query.filter(
        User.id.in_({r.created_by for rows in greetings.values() for r in rows if r.created_by} or {0}))}
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym.id)}
    items = []
    for person in people:
        m = by_id[person['id']]
        rows = [r for r in greetings.get(m.id, []) if birthday_rules.greeted([r.created_at.date()], person['date'])]
        last = rows[-1] if rows else None
        items.append({
            'id': m.id, 'name': m.name, 'last_name': m.last_name, 'short_name': person['name'],
            'date': person['date'].isoformat(), 'label': person['label'], 'group': person['group'],
            'turning': person['turning'], 'whatsapp': whatsapp_number(m.phone),
            'branch_name': branch_names.get(m.branch_id),
            'greeting': birthday_rules.greeting(m.name, gym.gym_name),
            'greeted': {'id': last.id, 'at': last.created_at.isoformat() + 'Z', 'channel': last.channel,
                        'channel_label': FOLLOWUP_CHANNELS.get(last.channel, last.channel),
                        'by': authors.get(last.created_by)} if last else None,
        })
    return {'today': today.isoformat(), 'items': items, 'people': people,
            'missing': sum(1 for m in members if not m.birth_date), 'total': len(members)}


def collect_drifting(user, gym, now):
    """Alumnas que se están alejando (reglas en drift.py) y cuántas volvieron tras el mensaje del estudio."""
    today = now.date()
    clients = User.query.filter(User.gym_settings_id == gym.id, User.role == 'cliente')
    limit = staff_branch_id(user, gym)
    if limit:
        clients = clients.filter(db.or_(User.branch_id == limit, User.branch_id.is_(None)))
    members = {m.id: m for m in clients}
    if not members:
        return {'items': [], 'back': 0, 'tracking_start': None}
    ids = list(members)
    by_email = {m.email.strip().lower(): m.id for m in members.values() if m.email}
    cutoff = datetime.combine(drift_rules.recent_cutoff(today), datetime.min.time())

    visits = {i: [] for i in ids}
    last_ever, total, upcoming, booked_at = {}, {}, set(), {}

    def add(uid, status, attended, created_at, starts_at):
        booked_at.setdefault(uid, []).append(created_at)
        if starts_at > now:
            upcoming.add(uid)
            return
        if status != 'confirmed':
            return
        if starts_at >= cutoff:
            visits[uid].append({'at': starts_at, 'attended': attended})
        if attended is not False:
            total[uid] = total.get(uid, 0) + 1
            if uid not in last_ever or starts_at.date() > last_ever[uid]:
                last_ever[uid] = starts_at.date()

    for uid, status, attended, created_at, starts_at in db.session.query(
            ClassBooking.user_id, ClassBooking.status, ClassBooking.attended, ClassBooking.created_at,
            ClassSession.starts_at).join(ClassSession, ClassSession.id == ClassBooking.session_id).filter(
            ClassBooking.user_id.in_(ids), ClassBooking.status.in_(('confirmed', 'waitlist')),
            ClassSession.is_active.is_(True)):
        add(uid, status, attended, created_at, starts_at)
    if by_email:
        for email, status, attended, created_at, starts_at in db.session.query(
                PublicClassBooking.client_email, PublicClassBooking.status, PublicClassBooking.attended,
                PublicClassBooking.created_at, ClassSession.starts_at).join(
                ClassSession, ClassSession.id == PublicClassBooking.session_id).filter(
                ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
                db.func.lower(PublicClassBooking.client_email).in_(list(by_email)),
                PublicClassBooking.status.in_(('confirmed', 'waitlist'))):
            uid = by_email.get(str(email or '').strip().lower())
            if uid:
                add(uid, status, attended, created_at, starts_at)

    # Desde cuándo el estudio reserva con la app: las importadas sin historia cuentan desde ahí.
    starts = [db.session.query(db.func.min(ClassSession.starts_at)).join(
        model, model.session_id == ClassSession.id).filter(ClassSession.gym_settings_id == gym.id).scalar()
        for model in (ClassBooking, PublicClassBooking)]
    starts = [x for x in starts if x]
    tracking_start = min(starts).date() if starts else None

    renewed = {r[0] for r in db.session.query(MembershipContract.user_id).filter(
        MembershipContract.user_id.in_(ids), MembershipContract.status == 'upcoming')}
    followups = MemberFollowup.query.filter(MemberFollowup.gym_settings_id == gym.id, MemberFollowup.kind == 'drift',
                                            MemberFollowup.user_id.in_(ids)).order_by(MemberFollowup.created_at.desc()).all()
    last_followup = {}
    for row in followups:
        last_followup.setdefault(row.user_id, row)
    authors = {u.id: u.name for u in User.query.filter(User.id.in_({f.created_by for f in last_followup.values() if f.created_by} or {0}))}
    since = datetime.utcnow() - timedelta(days=FOLLOWUP_BACK_DAYS)
    back = {f.user_id for f in followups if f.created_at >= since
            and drift_rules.came_back(f.created_at, booked_at.get(f.user_id, []))}
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym.id)}

    items = []
    for uid, m in members.items():
        follow = last_followup.get(uid)
        near_end = m.plan_end_date and 0 <= (m.plan_end_date - today).days <= drift_rules.UNUSED_DAYS
        result = drift_rules.assess({
            'visits': visits[uid], 'last_ever': last_ever.get(uid), 'total_came': total.get(uid, 0),
            'has_upcoming': uid in upcoming, 'plan_status': m.plan_status, 'plan_end_date': m.plan_end_date,
            'renewed': uid in renewed, 'membership_start': m.membership_start,
            'credits_left': m.class_credits, 'unlimited': bool(near_end and user_has_unlimited_classes(m, today)),
            'last_contact': follow.created_at.date() if follow else None,
        }, today, tracking_start)
        if not result:
            continue
        items.append({
            'id': m.id, 'name': m.name, 'last_name': m.last_name, 'short_name': _short_name(m.name, m.last_name),
            'phone': m.phone, 'whatsapp': whatsapp_number(m.phone),
            'branch_name': branch_names.get(m.branch_id), 'plan': m.plan,
            'plan_end_date': m.plan_end_date.isoformat() if m.plan_end_date else None,
            'level': result['level'], 'score': result['score'], 'reasons': result['reasons'],
            'days_away': result['days_away'],
            'last_visit': result['last_visit'].isoformat() if result['last_visit'] else None,
            'slot': result['slot'], 'contacted': result['contacted'],
            'last_contact': {'at': follow.created_at.isoformat() + 'Z', 'channel': follow.channel,
                             'channel_label': FOLLOWUP_CHANNELS.get(follow.channel, follow.channel),
                             'note': follow.note, 'by': authors.get(follow.created_by)} if follow else None,
            'message': drift_rules.message(m.name, gym.gym_name, result, m.plan_end_date),
        })
    items.sort(key=drift_rules.sort_key)
    return {'items': items, 'back': len(back), 'tracking_start': tracking_start.isoformat() if tracking_start else None}


def send_morning_summaries(now=None):
    """Manda el resumen de la mañana al celular del admin y de recepción que activaron los avisos. Una vez por día."""
    now = now or local_now()
    if not morning_rules.in_send_window(now):
        return 0
    subscribed = db.session.query(PushSubscription.user_id)
    sent = 0
    for gym in GymSettings.query.all():
        people = User.query.filter(User.id.in_(subscribed), db.or_(
            db.and_(User.id == gym.admin_id, User.role == 'admin'),
            db.and_(User.gym_settings_id == gym.id, User.role == STAFF_ROLE))).all()
        for person in people:
            summary = build_morning_summary(person, gym, now)
            if not summary['worth_sending'] or not claim_notice(person.id, 'morning_summary', now.date().isoformat()):
                continue
            db.session.commit()
            page = 'admin-dashboard' if person.role == 'admin' else 'admin-bookings'
            sent += send_push_now([person.id], {'title': summary['title'], 'body': summary['push']},
                                  url=f'/Menu.html?page={page}', tag='morning-summary')
    db.session.commit()
    return sent


def send_use_classes_reminders(now=None):
    """Avisa a quien tiene clases sin reservar y el abono por vencer (una vez a la semana del fin y otra a 2 días)."""
    now = now or local_now()
    today = now.date()
    sent = 0
    members = User.query.filter(
        User.role == 'cliente', User.plan_status == 'active', User.class_credits > 0,
        User.class_credits_until >= today,
        User.class_credits_until <= today + timedelta(days=recovery_rules.USE_CLASSES_DAYS),
        User.id.in_(db.session.query(PushSubscription.user_id))).all()
    for member in members:
        normalize_user_class_credits(member)
        info = recovery_rules.classes_to_use(member.class_credits, user_has_unlimited_classes(member, today),
                                             member.class_credits_until, today)
        if not info or not info['urgent']:
            continue
        stage = 'last' if info['days_left'] <= 2 else 'week'
        if not claim_notice(member.id, 'use_classes', f"{info['until']}:{stage}"):
            continue
        db.session.commit()
        gym_settings = get_gym_settings_for_user(member)
        sent += send_push_now([member.id], recovery_rules.use_classes_message(
            info['classes'], member.class_credits_until, today), url=gym_app_url(gym_settings), tag='use-classes')
    db.session.commit()
    return sent


PROGRESS_PHOTO_MAX_BYTES = 12 * 1024 * 1024
PROGRESS_PHOTO_MAX_SIDE = 1280
PROGRESS_JPEG_MAX_PIXELS = 80_000_000   # cámaras de 50 MP entran; el JPEG se decodifica achicado
PROGRESS_OTHER_MAX_PIXELS = 25_000_000  # PNG y WEBP se decodifican enteros


def progress_folder():
    """Carpeta privada de las fotos de avance (dentro del volumen de uploads, fuera de lo que sirve /uploads)."""
    folder = os.path.join(app.config['UPLOAD_FOLDER'], 'private', 'progress')
    os.makedirs(folder, exist_ok=True)
    return folder


def save_progress_photo(upload):
    """Guarda la foto achicada, derecha y sin los datos ocultos del celular (lugar, fecha, modelo). Devuelve
    (nombre_de_archivo, None) o (None, error)."""
    import warnings
    from io import BytesIO
    from PIL import Image, ImageOps, UnidentifiedImageError
    data = upload.read(PROGRESS_PHOTO_MAX_BYTES + 1)
    if len(data) > PROGRESS_PHOTO_MAX_BYTES:
        return None, 'La foto es muy pesada (máximo 12 MB).'
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            # JPEG también abre las MPO (fotos dobles de algunos celulares).
            with Image.open(BytesIO(data), formats=('JPEG', 'PNG', 'WEBP')) as image:
                # Open lee solo el encabezado: se rechazan las imágenes gigantes antes de decodificarlas.
                jpeg = image.format in ('JPEG', 'MPO')
                if image.width * image.height > (PROGRESS_JPEG_MAX_PIXELS if jpeg else PROGRESS_OTHER_MAX_PIXELS):
                    return None, 'La foto es demasiado grande. Probá con otra o sacala de nuevo.'
                if jpeg:  # el JPEG se decodifica ya achicado: menos memoria
                    image.draft('RGB', (PROGRESS_PHOTO_MAX_SIDE * 2, PROGRESS_PHOTO_MAX_SIDE * 2))
                orientation = image.getexif().get(0x0112)
                image.thumbnail((PROGRESS_PHOTO_MAX_SIDE, PROGRESS_PHOTO_MAX_SIDE))
                image = image.convert('RGB')
                if orientation:
                    exif = image.getexif()
                    exif[0x0112] = orientation
                    image.info['exif'] = exif.tobytes()
                image = ImageOps.exif_transpose(image)
            filename = f'{uuid.uuid4().hex}.jpg'
            # Sin exif=...: se guarda una imagen nueva, sin los metadatos del original.
            image.save(os.path.join(progress_folder(), filename), 'JPEG', quality=85, optimize=True)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None, 'La foto es demasiado grande. Probá con otra o sacala de nuevo.'
    except (UnidentifiedImageError, OSError, ValueError):
        return None, 'No pudimos leer la foto. Probá con otra.'
    return filename, None


def delete_progress_photo(filename):
    if filename and re.fullmatch(r'[0-9a-f]{32}\.jpg', filename):
        try:
            os.remove(os.path.join(progress_folder(), filename))
        except FileNotFoundError:
            pass


def send_progress_photo(check):
    from flask import send_from_directory
    if not check.photo_file or not re.fullmatch(r'[0-9a-f]{32}\.jpg', check.photo_file):
        return build_error_response('Sin foto', 404, 'not_found')
    response = send_from_directory(progress_folder(), check.photo_file, mimetype='image/jpeg', max_age=0)
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def attended_counts(users, before=None):
    """Clases a las que vino cada alumna (confirmadas, ya empezadas, sin «Faltó»), sumando las dos tablas."""
    users = [u for u in users if u]
    if not users:
        return {}
    before = before or local_now()
    ids = [u.id for u in users]
    counts = dict(db.session.query(ClassBooking.user_id, db.func.count(ClassBooking.id)).join(
        ClassSession, ClassSession.id == ClassBooking.session_id).filter(
        ClassBooking.user_id.in_(ids), ClassBooking.status == 'confirmed', ClassSession.starts_at < before,
        db.or_(ClassBooking.attended.is_(None), ClassBooking.attended.is_(True))).group_by(ClassBooking.user_id))
    by_email = {u.email.strip().lower(): u for u in users if u.email}
    if by_email:
        for email, gym_id, count in db.session.query(
                db.func.lower(PublicClassBooking.client_email), ClassSession.gym_settings_id,
                db.func.count(PublicClassBooking.id)).join(
                ClassSession, ClassSession.id == PublicClassBooking.session_id).filter(
                db.func.lower(PublicClassBooking.client_email).in_(list(by_email)),
                PublicClassBooking.status == 'confirmed', ClassSession.starts_at < before,
                db.or_(PublicClassBooking.attended.is_(None), PublicClassBooking.attended.is_(True))).group_by(
                db.func.lower(PublicClassBooking.client_email), ClassSession.gym_settings_id):
            member = by_email.get(email)
            if member and member.gym_settings_id == gym_id:
                counts[member.id] = counts.get(member.id, 0) + count
    return counts


def _progress_owner():
    """(alumna, None) o (None, error). Si la contraseña la puso el estudio, primero tiene que elegir la suya."""
    user = get_authenticated_user()
    if not user or (user.role or 'cliente') != 'cliente':
        return None, build_error_response('Solo para alumnas', 403, 'forbidden')
    if user.password_by_staff:
        return None, build_error_response(
            'Para cuidar tus fotos, primero elegí tu propia contraseña en «Perfil».', 403, 'own_password_required')
    return user, None


def _progress_flags(user):
    """Lo mínimo de «Mis avances» para los avisos de la página: controles, si toca uno y el festejo reciente."""
    if (user.role or 'cliente') != 'cliente':
        return None
    dates = [d for d, in db.session.query(ProgressCheck.taken_on).filter_by(user_id=user.id)]
    attended = attended_counts([user]).get(user.id, 0)
    return {'checks': len(dates), 'due': progress_rules.is_due(dates, local_now().date()), 'attended': attended,
            'locked': bool(user.password_by_staff),
            'milestone': progress_rules.fresh_milestone(attended, slack=5)}


def _serialize_progress(user, checks, today, with_photos_url=None):
    dates = [c.taken_on for c in checks]
    answers = [{'back': c.back, 'energy': c.energy, 'flexibility': c.flexibility} for c in checks]
    due = progress_rules.next_due(dates)
    attended = attended_counts([user]).get(user.id, 0)
    return {
        'checks': [{'id': c.id, 'taken_on': c.taken_on.isoformat(), 'has_photo': bool(c.photo_file),
                    'back': c.back, 'energy': c.energy, 'flexibility': c.flexibility, 'note': c.note,
                    'photo_url': with_photos_url(c) if (with_photos_url and c.photo_file) else None}
                   for c in checks],
        'comparison': progress_rules.comparison(answers[0], answers[-1]) if len(answers) > 1 else [],
        'months': progress_rules.months_between(dates[0], today) if dates else 0,
        'next_due': due.isoformat() if due else None,
        'due': progress_rules.is_due(dates, today),
        'shared': bool(user.progress_shared),
        'attended': attended,
        'next_milestone': progress_rules.next_milestone(attended),
        'questions': list(progress_rules.QUESTIONS),
    }


def send_progress_notices(now=None):
    """Avisos de avances por la app: el control de avance (a los 3 meses del antes, después cada 5)
    y el festejo de clases cumplidas. Cada uno una sola vez (`push_notices`). Sin fotos ni respuestas."""
    now = now or local_now()
    today = now.date()
    sent = 0
    subscribed = db.session.query(PushSubscription.user_id)
    members = User.query.filter(User.role == 'cliente', User.id.in_(subscribed)).all()
    if not members:
        return 0
    checks = {}
    for user_id, taken_on in db.session.query(ProgressCheck.user_id, ProgressCheck.taken_on).filter(
            ProgressCheck.user_id.in_([m.id for m in members])):
        checks.setdefault(user_id, []).append(taken_on)
    counts = attended_counts(members, now)
    gyms = {}
    for member in members:
        gym = gyms.setdefault(member.gym_settings_id, db.session.get(GymSettings, member.gym_settings_id)
                              if member.gym_settings_id else None)
        dates = checks.get(member.id, [])
        if progress_rules.is_due(dates, today):
            due = progress_rules.next_due(dates)
            if claim_notice(member.id, 'progress_check', due.isoformat()):
                db.session.commit()
                sent += send_push_now([member.id], progress_rules.reminder_message(
                    len(dates), progress_rules.months_between(max(dates), today)),
                    url=gym_app_url(gym, 'ver=avances'), tag='progress-check')
        count = counts.get(member.id, 0)
        reached = progress_rules.fresh_milestone(count)
        if reached and claim_notice(member.id, 'milestone', str(reached)):
            db.session.commit()
            sent += send_push_now([member.id], progress_rules.milestone_message(reached, gym.gym_name if gym else ''),
                                  url=gym_app_url(gym, 'ver=avances'), tag='milestone')
    db.session.commit()
    return sent


def materialize_recurring_class_sessions(gym_settings_id, horizon_days):
    if not gym_settings_id or not isinstance(horizon_days, int) or horizon_days <= 0:
        return

    now_local = local_now()
    until_local = now_local + timedelta(days=horizon_days)

    rules = ClassRecurrenceRule.query.filter_by(gym_settings_id=gym_settings_id, is_active=True).all()
    if not rules:
        return
    # Los feriados del estudio no generan clases: si se borra el feriado, la próxima pasada las crea.
    closed = {}
    for holiday in StudioHoliday.query.filter(StudioHoliday.gym_settings_id == gym_settings_id,
                                              StudioHoliday.date >= now_local.date(),
                                              StudioHoliday.date <= until_local.date()).all():
        closed.setdefault(holiday.date, []).append(holiday.branch_id)

    created_count = 0
    for rule in rules:
        if not rule.anchor_starts_at:
            continue

        first = rule.anchor_starts_at
        # Find first occurrence within [now, until)
        while first < now_local:
            first = first + timedelta(days=7)

        existing_rows = db.session.query(ClassSession.starts_at).filter(
            ClassSession.recurrence_id == rule.id,
            ClassSession.starts_at >= first - timedelta(days=7),
            ClassSession.starts_at < until_local,
        ).all()
        existing = {row[0] for row in existing_rows}

        next_dt = first
        to_add = []
        while next_dt < until_local:
            if any(holiday_rules.holiday_applies(b, rule.branch_id) for b in closed.get(next_dt.date(), ())):
                next_dt = next_dt + timedelta(days=7)
                continue
            if next_dt not in existing:
                to_add.append(ClassSession(
                    class_type=rule.class_type,
                    instructor=rule.instructor,
                    starts_at=next_dt,
                    room=rule.room,
                    capacity=rule.capacity,
                    is_active=bool(rule.is_active),
                    recurrence_id=rule.id,
                    created_by=rule.created_by,
                    gym_settings_id=rule.gym_settings_id,
                    branch_id=rule.branch_id,
                ))
            next_dt = next_dt + timedelta(days=7)

        if to_add:
            db.session.add_all(to_add)
            created_count += len(to_add)

    if created_count:
        db.session.commit()


with app.app_context():
    try:
        db.create_all()
        ensure_schema_updates()
    except IntegrityError:
        db.session.rollback()


@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({
        'status': 'healthy',
        'version': '1.0.0',
        'timestamp': datetime.now().isoformat(),
        'correlation_id': getattr(g, 'correlation_id', None)
    })


@app.route('/api/v1/health', methods=['GET'])
def health_check_v1():
    return health_check()


@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.json or {}

    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    name = (data.get('name') or '').strip()
    last_name = (data.get('last_name') or '').strip() or None

    if not email or not password or not name:
        return build_error_response('Nombre, email y contraseña son obligatorios', 400, 'validation_error')
    details, detail_errors = validate_self_details(
        {k: data.get(k) for k in ('birth_date', 'phone') if data.get(k) not in (None, '')}, local_now().date())
    if detail_errors:
        return build_error_response(next(iter(detail_errors.values())), 400, 'validation_error')

    gym_settings = None
    gym_settings_id = data.get('gym_settings_id')
    gym_subdomain = (data.get('gym_subdomain') or '').strip().lower()

    if gym_settings_id is not None:
        try:
            gym_settings = GymSettings.query.get(int(gym_settings_id))
        except (TypeError, ValueError):
            gym_settings = None
    elif gym_subdomain:
        gym_settings = get_gym_settings_for_subdomain(gym_subdomain)

    if not gym_settings:
        return build_error_response('Seleccioná un gimnasio válido para registrarte', 400, 'validation_error')

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'El email ya está registrado'}), 400

    initials = ''.join([n[0] for n in name.split()])[:2].upper() or 'U'
    
    user = User(
        email=email,
        password=bcrypt.generate_password_hash(password).decode('utf-8'),
        name=name,
        last_name=last_name,
        avatar_initials=initials,
        gym_settings_id=gym_settings.id,
        birth_date=details.get('birth_date'),
        phone=details.get('phone'),
    )
    
    db.session.add(user)
    db.session.commit()
    
    if user.role == 'admin':
        gym_settings = GymSettings(admin_id=user.id)
        db.session.add(gym_settings)
        db.session.commit()
    
    token = issue_token(user)
    
    return jsonify({
        'success': True,
        'token': token,
        'user': {
            'id': user.id,
            'email': user.email,
            'name': user.name,
            'avatar_initials': user.avatar_initials,
            'gym_settings_id': user.gym_settings_id,
            'gym_name': gym_settings.gym_name,
            'gym_subdomain': gym_settings.gym_subdomain,
        }
    }), 201


@app.route('/api/auth/gyms', methods=['GET'])
@app.route('/api/gym/public-list', methods=['GET'])
def get_public_gym_list():
    gyms = GymSettings.query.order_by(GymSettings.gym_name.asc()).all()
    return jsonify({
        'gyms': [
            {
                'id': gym.id,
                'gym_name': gym.gym_name or 'Mi Gimnasio',
                'gym_subdomain': gym.gym_subdomain,
            }
            for gym in gyms
            if gym.gym_subdomain
        ]
    })


def issue_token(user):
    """Token de sesión con la versión vigente del usuario (para poder revocarlo) y la duración según el rol."""
    return create_access_token(
        identity=str(user.id),
        additional_claims={'tv': int(user.token_version or 0)},
        expires_delta=session_lifetime(user.role, MEMBER_SESSION_DAYS, STAFF_SESSION_HOURS),
    )


def revoke_sessions(user):
    """Cierra las sesiones abiertas del usuario en todos los dispositivos, y borra sus llaves de huella: después
    de cambiar la clave o perder el acceso, ningún celular viejo puede volver a entrar sin la clave nueva."""
    user.token_version = int(user.token_version or 0) + 1
    if user.id:
        PasskeyCredential.query.filter_by(user_id=user.id).delete()


def _client_ip():
    # Detrás de nginx la IP real llega en X-Real-IP (la fija nginx, no el cliente).
    return request.headers.get('X-Real-IP') or request.remote_addr or 'desconocida'


def _login_wait_seconds(limits, now):
    wait = 0
    for key, max_failures in limits:
        row = LoginAttempt.query.filter_by(key=key).first()
        if row:
            wait = max(wait, login_lock_remaining(row.failures, row.window_start, now, max_failures))
    return wait


def _record_login_failure(keys, now):
    for key in keys:
        row = LoginAttempt.query.filter_by(key=key).with_for_update().first()
        if not row:
            row = LoginAttempt(key=key, failures=0)
            db.session.add(row)
        row.failures, row.window_start = register_failure(row.failures, row.window_start, now)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()  # Otro intento simultáneo creó la fila: alcanza con ese registro.


_DUMMY_PASSWORD_HASH = None


def _check_password(user, password):
    global _DUMMY_PASSWORD_HASH
    if not user or not user.password:
        # Mismo costo que una clave real: el tiempo de respuesta no revela si el usuario existe.
        _DUMMY_PASSWORD_HASH = _DUMMY_PASSWORD_HASH or bcrypt.generate_password_hash(secrets.token_urlsafe(16))
        bcrypt.check_password_hash(_DUMMY_PASSWORD_HASH, password or 'x')
        return False
    try:
        return bcrypt.check_password_hash(user.password, password)
    except ValueError:
        return False  # Hash dañado o heredado: no debe romper el ingreso.


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Ingreso con email o DNI y contraseña. Desde la página de un gimnasio llega `subdomain`, que
    desambigua el DNI (es único por gimnasio, no en todo el sistema)."""
    data = request.get_json(silent=True) or {}
    raw_identifier = data.get('identifier') if data.get('identifier') not in (None, '') else data.get('email')
    password = data.get('password') or ''
    kind, value = parse_login_identifier(raw_identifier)
    subdomain = str(data.get('subdomain') or '').strip().lower()
    gym = get_gym_settings_for_subdomain(subdomain) if subdomain and kind == 'dni' else None

    now = datetime.utcnow()
    account_key = f"{kind or 'raw'}:{value or str(raw_identifier or '').strip().lower()}:{gym.id if gym else ''}"[:200]
    ip_key = f'ip:{_client_ip()}'[:200]
    wait = _login_wait_seconds([(account_key, MAX_FAILURES_PER_ACCOUNT), (ip_key, MAX_FAILURES_PER_IP)], now)
    if wait:
        minutes = max(round(wait / 60), 1)
        return jsonify({'error': f'Demasiados intentos fallidos. Probá de nuevo en {minutes} minuto{"s" if minutes > 1 else ""}.',
                        'code': 'too_many_attempts', 'retry_after': wait}), 429

    candidates = []
    if kind == 'email':
        candidates = User.query.filter_by(email=value).all()
    elif kind == 'dni':
        query = User.query.filter_by(dni=value)
        if gym:
            query = query.filter_by(gym_settings_id=gym.id)
        candidates = query.order_by(User.id).limit(5).all()
    matches = [user for user in candidates if _check_password(user, password)]
    if not candidates:
        _check_password(None, password)

    if len(matches) != 1:
        _record_login_failure([account_key, ip_key], now)
        if len(matches) > 1:
            return jsonify({'error': 'Ese DNI está en más de un gimnasio: entrá desde la página de tu gimnasio',
                            'code': 'ambiguous_dni'}), 400
        return jsonify({'error': 'Usuario o contraseña incorrectos', 'code': 'invalid_credentials'}), 401
    user = matches[0]
    if user.app_access_enabled is False:
        return jsonify({'error': 'Tu acceso está deshabilitado: consultá con el gimnasio'}), 403
    LoginAttempt.query.filter_by(key=account_key).delete()
    return _login_success(user)


def _login_success(user):
    """Respuesta de un ingreso correcto (con clave o con huella): token nuevo y datos básicos."""
    current_credits = normalize_user_class_credits(user)
    db.session.commit()
    token = issue_token(user)
    return jsonify({
        'success': True,
        'token': token,
        'user': {
            'id': user.id,
            'email': user.email,
            'name': user.name,
            'last_name': user.last_name,
            'avatar_initials': user.avatar_initials,
            'plan': user.plan,
            'plan_status': user.plan_status,
            'class_credits': current_credits,
            'class_credits_total': int(user.class_credits_total or current_credits),
            'classes_unlimited': user_has_unlimited_classes(user),
            'role': user.role or 'cliente'
        }
    })


def _passkey_party():
    return passkey_rules.relying_party(request.host, os.getenv('WEBAUTHN_RP_ID'), os.getenv('WEBAUTHN_ORIGINS'))


def _too_many_open_challenges():
    """Freno a quien pida desafíos sin parar desde una conexión (cada uno dura pocos minutos). Es por conexión
    para que nadie pueda dejar sin huella a los demás."""
    WebAuthnChallenge.query.filter(WebAuthnChallenge.expires_at < datetime.utcnow()).delete()
    return (WebAuthnChallenge.query.filter_by(client_ip=_client_ip()[:64]).count()
            >= passkey_rules.MAX_OPEN_CHALLENGES_PER_IP)


def _new_webauthn_challenge(purpose, challenge, user_id=None):
    now = datetime.utcnow()
    row = WebAuthnChallenge(id=secrets.token_urlsafe(32), purpose=purpose, user_id=user_id,
                            challenge=bytes_to_base64url(challenge), client_ip=_client_ip()[:64],
                            expires_at=now + passkey_rules.CHALLENGE_TTL)
    db.session.add(row)
    return row


def _take_webauthn_challenge(challenge_id, purpose, user_id=None):
    """Devuelve el desafío (bytes) y lo borra: un pedido de huella sirve una sola vez."""
    if not isinstance(challenge_id, str) or len(challenge_id) > 64:
        return None
    row = (WebAuthnChallenge.query.filter_by(id=challenge_id, purpose=purpose)
           .with_for_update().first())
    if not row:
        return None
    db.session.delete(row)
    db.session.flush()
    if row.expires_at < datetime.utcnow() or (user_id is not None and row.user_id != user_id):
        return None
    return base64url_to_bytes(row.challenge)


def _passkey_transports(raw):
    valid = {t.value for t in AuthenticatorTransport}
    return [t for t in (raw or []) if isinstance(t, str) and t in valid][:6]


@app.route('/api/auth/passkeys', methods=['GET'])
@jwt_required()
def list_passkeys():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    rows = PasskeyCredential.query.filter_by(user_id=user.id).order_by(PasskeyCredential.created_at.desc()).all()
    return jsonify({'passkeys': [{
        'id': r.id, 'credential_id': r.credential_id, 'label': r.label or 'Dispositivo',
        'created_at': r.created_at.isoformat() if r.created_at else None,
        'last_used_at': r.last_used_at.isoformat() if r.last_used_at else None,
    } for r in rows]})


@app.route('/api/auth/passkeys/<int:passkey_id>', methods=['DELETE'])
@jwt_required()
def delete_passkey(passkey_id):
    user = get_authenticated_user()
    row = PasskeyCredential.query.filter_by(id=passkey_id, user_id=user.id).first() if user else None
    if not row:
        return build_error_response('No encontrado', 404, 'not_found')
    db.session.delete(row)
    create_audit_log('passkey_deleted', 'user', entity_id=user.id, actor_user_id=user.id)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/auth/passkeys/register/options', methods=['POST'])
@jwt_required()
def passkey_register_options():
    """Primer paso para activar la huella en este celular (con la sesión ya abierta)."""
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    existing = PasskeyCredential.query.filter_by(user_id=user.id).all()
    if len(existing) >= passkey_rules.MAX_PASSKEYS_PER_USER:
        return build_error_response('Ya tenés demasiados dispositivos con huella: borrá alguno en «Mi cuenta»',
                                    400, 'too_many_passkeys')
    if _too_many_open_challenges():
        db.session.commit()
        return build_error_response('Hay demasiados pedidos de huella. Probá de nuevo en unos minutos.',
                                    429, 'too_many_attempts')
    rp_id, _origins = _passkey_party()
    gym = db.session.get(GymSettings, user.gym_settings_id) if user.gym_settings_id else None
    full_name = ' '.join(filter(None, [user.name, user.last_name])) or 'Alumno'
    options = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name=(gym.gym_name if gym and gym.gym_name else BRAND_NAME)[:60],
        user_id=str(user.id).encode(),
        user_name=(user.email or user.dni or full_name)[:120],
        user_display_name=full_name[:120],
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id)) for c in existing],
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    row = _new_webauthn_challenge('register', options.challenge, user.id)
    db.session.commit()
    return jsonify({'challenge_id': row.id, 'options': json.loads(webauthn.options_to_json(options))})


@app.route('/api/auth/passkeys/register/verify', methods=['POST'])
@jwt_required()
def passkey_register_verify():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    data = request.get_json(silent=True) or {}
    credential = data.get('credential')
    challenge = _take_webauthn_challenge(data.get('challenge_id'), 'register', user.id)
    if not challenge or not isinstance(credential, dict):
        db.session.commit()
        return build_error_response('El pedido de huella venció. Probá de nuevo.', 400, 'validation_error')
    rp_id, origins = _passkey_party()
    try:
        verified = webauthn.verify_registration_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
            expected_origin=origins, require_user_verification=True)
    except Exception:
        db.session.commit()
        return build_error_response('No se pudo activar la huella en este dispositivo', 400, 'passkey_invalid')
    credential_id = bytes_to_base64url(verified.credential_id)
    if PasskeyCredential.query.filter_by(credential_id=credential_id).first():
        db.session.commit()
        return build_error_response('Este dispositivo ya tiene la huella activada', 409, 'conflict')
    transports = _passkey_transports((credential.get('response') or {}).get('transports'))
    db.session.add(PasskeyCredential(
        user_id=user.id, credential_id=credential_id, public_key=verified.credential_public_key,
        sign_count=verified.sign_count, transports=','.join(transports),
        label=passkey_rules.device_label(request.headers.get('User-Agent'))))
    create_audit_log('passkey_created', 'user', entity_id=user.id, actor_user_id=user.id)
    db.session.commit()
    return jsonify({'success': True, 'credential_id': credential_id}), 201


@app.route('/api/auth/passkeys/login/options', methods=['POST'])
def passkey_login_options():
    """Primer paso para entrar con huella. No dice si una cuenta tiene huella: el celular elige la llave."""
    data = request.get_json(silent=True) or {}
    if _too_many_open_challenges():
        db.session.commit()
        return build_error_response('Hay demasiados pedidos de huella. Probá de nuevo en unos minutos.',
                                    429, 'too_many_attempts')
    rp_id, _origins = _passkey_party()
    allow = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(cid))
             for cid in passkey_rules.remembered_ids(data.get('credential_ids'))]
    options = webauthn.generate_authentication_options(
        rp_id=rp_id, allow_credentials=allow, user_verification=UserVerificationRequirement.REQUIRED)
    row = _new_webauthn_challenge('login', options.challenge)
    db.session.commit()
    return jsonify({'challenge_id': row.id, 'options': json.loads(webauthn.options_to_json(options))})


@app.route('/api/auth/passkeys/login/verify', methods=['POST'])
def passkey_login_verify():
    data = request.get_json(silent=True) or {}
    now = datetime.utcnow()
    ip_key = f'ip:{_client_ip()}'[:200]
    wait = _login_wait_seconds([(ip_key, MAX_FAILURES_PER_IP)], now)
    if wait:
        return jsonify({'error': 'Demasiados intentos fallidos. Probá de nuevo en unos minutos.',
                        'code': 'too_many_attempts', 'retry_after': wait}), 429
    credential = data.get('credential')
    challenge = _take_webauthn_challenge(data.get('challenge_id'), 'login')
    raw_id = credential.get('id') if isinstance(credential, dict) else None
    row = (PasskeyCredential.query.filter_by(credential_id=raw_id).with_for_update().first()
           if passkey_rules.valid_credential_id(raw_id) else None)

    def fail(message, code, status=401):
        _record_login_failure([ip_key], now)
        db.session.commit()
        return jsonify({'error': message, 'code': code}), status

    if not challenge:
        return fail('El pedido de huella venció. Probá de nuevo.', 'challenge_expired', 400)
    if not row:
        # La llave ya no existe (se borró o se cambió la clave): el navegador debe olvidarla.
        return fail('Esta huella ya no está activa. Entrá con tu clave y volvé a activarla.', 'passkey_unknown')
    rp_id, origins = _passkey_party()
    try:
        verified = webauthn.verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origins,
            credential_public_key=row.public_key, credential_current_sign_count=row.sign_count,
            require_user_verification=True)
    except Exception:
        return fail('No se pudo comprobar la huella. Probá de nuevo o entrá con tu clave.', 'passkey_invalid')
    user_handle = (credential.get('response') or {}).get('userHandle')
    if user_handle and user_handle != bytes_to_base64url(str(row.user_id).encode()):
        return fail('No se pudo comprobar la huella. Probá de nuevo o entrá con tu clave.', 'passkey_invalid')
    user = db.session.get(User, row.user_id)
    if not user:
        return fail('Esta huella ya no está activa. Entrá con tu clave y volvé a activarla.', 'passkey_unknown')
    if user.app_access_enabled is False:
        db.session.commit()
        return jsonify({'error': 'Tu acceso está deshabilitado: consultá con el gimnasio'}), 403
    row.sign_count = verified.new_sign_count
    row.last_used_at = now
    create_audit_log('passkey_login', 'user', entity_id=user.id, actor_user_id=user.id)
    return _login_success(user)


@app.route('/api/auth/refresh', methods=['POST'])
@jwt_required()
def refresh_session():
    """Renueva la sesión mientras se usa la app: un alumno activo no tiene que volver a ingresar.
    Si el token todavía es reciente, se devuelve sin cambios (renewed=false)."""
    user = get_authenticated_user()
    claims = get_jwt()
    lifetime = session_lifetime(user.role, MEMBER_SESSION_DAYS, STAFF_SESSION_HOURS)
    issued_at = datetime.utcfromtimestamp(int(claims.get('iat', 0)))
    if not should_renew(issued_at, datetime.utcnow(), lifetime):
        return jsonify({'success': True, 'renewed': False})
    return jsonify({'success': True, 'renewed': True, 'token': issue_token(user)})


@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def get_current_user():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'Usuario no encontrado'}), 404
    
    current_credits = normalize_user_class_credits(user)
    db.session.commit()

    return jsonify({
        'id': user.id,
        'email': user.email,
        'name': user.name,
        'last_name': user.last_name,
        'avatar_initials': user.avatar_initials,
        'plan': user.plan,
        'plan_status': user.plan_status,
        'plan_end_date': user.plan_end_date.isoformat() if user.plan_end_date else None,
        'class_credits': current_credits,
        'class_credits_total': int(user.class_credits_total or current_credits),
        'class_credits_from': user.class_credits_from.isoformat() if user.class_credits_from else None,
        'class_credits_until': user.class_credits_until.isoformat() if user.class_credits_until else None,
        'classes_unlimited': user_has_unlimited_classes(user),
        'classes_to_use': recovery_rules.classes_to_use(
            current_credits, user_has_unlimited_classes(user), user.class_credits_until, local_now().date()),
        'current_weight': user.current_weight,
        'target_weight': user.target_weight,
        'height': user.height,
        'branch_id': user.branch_id,
        'birth_date': user.birth_date.isoformat() if user.birth_date else None,
        'phone': user.phone,
        'role': user.role or 'cliente',
        'has_intake': (user.role or 'cliente') == 'cliente'
                      and db.session.query(MemberIntake.id).filter_by(user_id=user.id).first() is not None,
        'progress': _progress_flags(user),
    })


@app.route('/api/me/account', methods=['GET'])
@jwt_required()
def get_my_account():
    """«Mi cuenta» de la alumna: abono en curso, clases pagas que le quedan, lo que debe, sus pagos y cómo renovar."""
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    credits = normalize_user_class_credits(user)
    db.session.commit()
    today = local_now().date()
    unlimited = user_has_unlimited_classes(user, today)
    current = current_contract(user)
    upcoming = upcoming_contracts(user)
    paid = contracts_paid([c.id for c in ([current] if current else []) + upcoming])

    def contract_view(contract, credits_left):
        return {'name': contract.name, 'starts_on': contract.starts_on.isoformat(),
                'ends_on': contract.ends_on.isoformat(), 'credits_total': contract.credits_total,
                'credits_left': credits_left, 'unlimited': contract.credits_total is None,
                **contract_money(contract, paid)}

    payments = (Payment.query.filter(Payment.user_id == user.id, Payment.kind == 'payment', Payment.voided_at.is_(None))
                .order_by(Payment.paid_on.desc(), Payment.id.desc()).limit(10).all())
    gym = db.session.get(GymSettings, user.gym_settings_id) if user.gym_settings_id else None
    return jsonify({
        'plan': {
            'name': user.plan if user.membership_type_id else None,
            'active': user.plan_status == 'active',
            'ends_on': user.plan_end_date.isoformat() if user.plan_end_date else None,
            'credits_left': None if unlimited else credits,
            'credits_total': None if unlimited else int(user.class_credits_total or credits),
            'credits_until': user.class_credits_until.isoformat() if user.class_credits_until else None,
            'unlimited': unlimited,
        },
        'current': contract_view(current, None if unlimited else credits) if current else None,
        'upcoming': [contract_view(c, c.credits_left) for c in upcoming],
        'payments': [{'paid_on': p.paid_on.isoformat(), 'amount': money(p.amount), 'method': p.method,
                      'description': p.description or ''} for p in payments],
        'plans': _public_membership_types(gym.id) if gym else [],
        'gym': {'name': gym.gym_name if gym else '', 'whatsapp': whatsapp_number(gym.phone) if gym else None},
    })


@app.route('/api/me/details', methods=['PUT'])
@jwt_required()
def update_my_details():
    """La alumna carga su cumpleaños y su celular (el estudio los usa para saludarla y escribirle)."""
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    data = request.get_json(silent=True) or {}
    changes, errors = validate_self_details(data, local_now().date())
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    for key, value in changes.items():
        setattr(user, key, value)
    if changes:
        create_audit_log('self_details_updated', 'user', user.id, actor_user_id=user.id, detail=','.join(sorted(changes)))
    db.session.commit()
    return jsonify({'success': True, 'birth_date': user.birth_date.isoformat() if user.birth_date else None,
                    'phone': user.phone})


@app.route('/api/me/progress', methods=['GET'])
@jwt_required()
def get_my_progress():
    """«Mis avances»: controles (el primero es el antes), comparación, próximo control y clases cumplidas."""
    user, error = _progress_owner()
    if error:
        return error
    checks = ProgressCheck.query.filter_by(user_id=user.id).order_by(ProgressCheck.taken_on, ProgressCheck.id).all()
    return jsonify(_serialize_progress(user, checks, local_now().date()))


@app.route('/api/me/progress', methods=['POST'])
@jwt_required()
def create_my_progress():
    """Nuevo control: foto opcional (multipart `photo`) y respuestas `back`, `energy`, `flexibility` (1 a 5), `note`."""
    user, error = _progress_owner()
    if error:
        return error
    upload = request.files.get('photo')
    has_photo = bool(upload and upload.filename)
    values, errors = progress_rules.validate_check(request.form, has_photo)
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    today = local_now().date()
    if ProgressCheck.query.filter_by(user_id=user.id, taken_on=today).count() >= 3:
        return build_error_response('Ya cargaste varios controles hoy. Probá mañana.', 429, 'too_many')
    filename = None
    if has_photo:
        filename, error = save_progress_photo(upload)
        if error:
            return build_error_response(error, 400, 'validation_error')
    check = ProgressCheck(user_id=user.id, gym_settings_id=user.gym_settings_id, taken_on=today, photo_file=filename,
                          back=values['back'], energy=values['energy'], flexibility=values['flexibility'],
                          note=values['note'])
    db.session.add(check)
    db.session.flush()
    create_audit_log('progress_check_created', 'progress_check', check.id, actor_user_id=user.id,
                     detail='photo' if filename else 'answers')
    db.session.commit()
    checks = ProgressCheck.query.filter_by(user_id=user.id).order_by(ProgressCheck.taken_on, ProgressCheck.id).all()
    return jsonify({'success': True, **_serialize_progress(user, checks, today)}), 201


@app.route('/api/me/progress/<int:check_id>', methods=['DELETE'])
@jwt_required()
def delete_my_progress(check_id):
    user, error = _progress_owner()
    if error:
        return error
    check = ProgressCheck.query.filter_by(id=check_id, user_id=user.id).first()
    if not check:
        return build_error_response('Control no encontrado', 404, 'not_found')
    delete_progress_photo(check.photo_file)
    db.session.delete(check)
    create_audit_log('progress_check_deleted', 'progress_check', check_id, actor_user_id=user.id)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/me/progress/<int:check_id>/photo', methods=['GET'])
@jwt_required()
def get_my_progress_photo(check_id):
    user, error = _progress_owner()
    if error:
        return error
    check = ProgressCheck.query.filter_by(id=check_id, user_id=user.id).first()
    if not check:
        return build_error_response('Control no encontrado', 404, 'not_found')
    return send_progress_photo(check)


@app.route('/api/me/progress/share', methods=['PUT'])
@jwt_required()
def share_my_progress():
    """La alumna elige si el estudio ve sus avances."""
    user, error = _progress_owner()
    if error:
        return error
    shared = (request.get_json(silent=True) or {}).get('shared') is True
    user.progress_shared = shared
    create_audit_log('progress_share_changed', 'user', user.id, actor_user_id=user.id, detail=f'shared={shared}')
    db.session.commit()
    return jsonify({'success': True, 'shared': shared})


@app.route('/api/v1/admin/members/<int:member_id>/progress', methods=['GET'])
@jwt_required()
def get_member_progress(member_id):
    """Avances de la alumna para el estudio: las clases cumplidas siempre; fotos y respuestas solo si ella comparte."""
    _admin, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    attended = attended_counts([member]).get(member.id, 0)
    if not member.progress_shared:
        return jsonify({'shared': False, 'attended': attended, 'next_milestone': progress_rules.next_milestone(attended)})
    checks = ProgressCheck.query.filter_by(user_id=member.id).order_by(ProgressCheck.taken_on, ProgressCheck.id).all()
    return jsonify(_serialize_progress(member, checks, local_now().date()))


@app.route('/api/v1/admin/members/<int:member_id>/progress/<int:check_id>/photo', methods=['GET'])
@jwt_required()
def get_member_progress_photo(member_id, check_id):
    _admin, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    check = ProgressCheck.query.filter_by(id=check_id, user_id=member.id).first()
    if not member.progress_shared or not check:
        return build_error_response('Foto no encontrada', 404, 'not_found')
    return send_progress_photo(check)


@app.route('/api/me/suggested-class', methods=['GET'])
@jwt_required()
def get_suggested_class():
    """La próxima clase que le conviene a la alumna según lo que suele reservar, para reservarla en un toque."""
    user = get_authenticated_user()
    if not user or user.role not in (None, 'cliente'):
        return jsonify({'suggestion': None})
    gym = get_gym_settings_for_user(user)
    if not gym:
        return jsonify({'suggestion': None})
    now = local_now()

    def mine(model, condition):
        return (db.session.query(model.session_id, model.status, ClassSession.starts_at, ClassSession.class_type,
                                 ClassSession.branch_id)
                .join(ClassSession, ClassSession.id == model.session_id)
                .filter(condition, ClassSession.gym_settings_id == gym.id,
                        ClassSession.starts_at >= now - recovery_rules.SUGGEST_LOOKBACK).all())

    rows = mine(ClassBooking, ClassBooking.user_id == user.id)
    if user.email:
        rows += mine(PublicClassBooking, PublicClassBooking.client_email == user.email)
    booked_ids = {r.session_id for r in rows}
    history = [{'starts_at': r.starts_at, 'class_type': r.class_type, 'branch_id': r.branch_id}
               for r in rows if r.status == 'confirmed']
    if not history:
        return jsonify({'suggestion': None})

    slots = {(h['starts_at'].weekday(), h['starts_at'].hour, h['starts_at'].minute, h['class_type'], h['branch_id'])
             for h in history}
    query = ClassSession.query.filter(
        ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= now + recovery_rules.SUGGEST_MIN_LEAD,
        ClassSession.starts_at <= now + recovery_rules.SUGGEST_AHEAD)
    branch_condition = visible_branch_filter(user, gym)
    if branch_condition is not None:
        query = query.filter(branch_condition)
    sessions = [s for s in query.order_by(ClassSession.starts_at).all()
                if (s.starts_at.weekday(), s.starts_at.hour, s.starts_at.minute, s.class_type, s.branch_id) in slots]
    upcoming = [{'session_id': s.id, 'starts_at': s.starts_at, 'class_type': s.class_type, 'branch_id': s.branch_id,
                 'booked': s.id in booked_ids,
                 'free': 0 if s.id in booked_ids else max(int(s.capacity or 0) - confirmed_bookings_count(s.id), 0)}
                for s in sessions]
    found = recovery_rules.suggest_next_class(history, upcoming, now)
    if not found:
        return jsonify({'suggestion': None})
    chosen, times = found
    session = db.session.get(ClassSession, chosen['session_id'])
    branch = db.session.get(Branch, session.branch_id) if session.branch_id else None
    rule_error = get_branch_error(user, session) or get_booking_error(user, session.starts_at.date())
    db.session.rollback()  # Las reglas pueden normalizar créditos: acá solo se consulta.
    return jsonify({'suggestion': {
        'session_id': session.id,
        'class_type': session.class_type,
        'instructor': session.instructor,
        'starts_at': session.starts_at.isoformat(),
        'day': session.starts_at.date().isoformat(),
        'time': session.starts_at.strftime('%H:%M'),
        'branch_name': branch.name if branch and len(active_branches(gym.id)) > 1 else None,
        'free': chosen['free'],
        'when': recovery_rules.when_label(session.starts_at, now.date()),
        'reason': recovery_rules.suggestion_reason(session.starts_at, session.class_type, times),
        'booking_error': rule_error,
    }})


PROMO_FEED_URL = os.getenv('PROMO_FEED_URL', 'https://compravendeaqui.com.ar/api/v1/promo/feed?src=alma')
PROMO_ALLOWED_HOSTS = tuple(h.strip().lower() for h in os.getenv(
    'PROMO_ALLOWED_HOSTS', ','.join(promo_rules.DEFAULT_ALLOWED_HOSTS)).split(',') if h.strip())
_promo_cache = {'items': [], 'expires': 0.0}
_promo_lock = threading.Lock()


def _promo_items():
    """Productos de CompraVendeAquí guardados unos minutos por proceso. Sin datos de nadie: solo se pide la tanda."""
    now = time_module.time()
    if now < _promo_cache['expires']:
        return _promo_cache['items']
    with _promo_lock:
        if now < _promo_cache['expires']:
            return _promo_cache['items']
        items, ttl = [], promo_rules.FEED_RETRY_SECONDS
        try:
            response = requests.get(PROMO_FEED_URL, timeout=promo_rules.FEED_TIMEOUT_SECONDS, allow_redirects=False,
                                    headers={'Accept': 'application/json', 'User-Agent': 'Alma-promo/1'})
            if response.status_code == 200:
                items = promo_rules.parse_feed(response.json(), PROMO_ALLOWED_HOSTS)
                ttl = promo_rules.FEED_TTL_SECONDS if items else promo_rules.FEED_RETRY_SECONDS
        except (requests.RequestException, ValueError):
            pass
        _promo_cache.update(items=items, expires=now + ttl)
        return items


@app.route('/api/promo/card', methods=['GET'])
def get_promo_card():
    """Un producto al azar de CompraVendeAquí para la tarjeta de publicidad, o null si no hay (se oculta)."""
    if not PROMO_FEED_URL or PROMO_FEED_URL == 'off' or not promo_rules.allowed_url(PROMO_FEED_URL, PROMO_ALLOWED_HOSTS):
        return jsonify({'item': None})
    items = _promo_items()
    response = jsonify({'item': secrets.choice(items) if items else None})
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/api/push/key', methods=['GET'])
def push_public_key():
    """Clave pública para que el navegador se suscriba a las notificaciones."""
    return jsonify({'enabled': True, 'public_key': get_vapid_keys()[0]})


@app.route('/api/push/subscriptions', methods=['POST'])
@jwt_required()
def save_push_subscription():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    data = request.get_json(silent=True) or {}
    endpoint = str(data.get('endpoint') or '').strip()
    keys = data.get('keys') if isinstance(data.get('keys'), dict) else {}
    p256dh, auth = str(keys.get('p256dh') or '').strip(), str(keys.get('auth') or '').strip()
    if (not push_service.is_allowed_endpoint(endpoint) or len(endpoint) > 1000
            or not re.fullmatch(r'[A-Za-z0-9_=-]{1,200}', p256dh) or not re.fullmatch(r'[A-Za-z0-9_=-]{1,100}', auth)):
        return build_error_response('Suscripción inválida', 400, 'validation_error')
    # Cada cuenta tiene su propia fila: registrar la dirección de otro celular no le quita ni le bloquea los avisos
    # a su dueño. Si el mismo navegador entra con otra cuenta (mismas claves, que solo tiene ese navegador), se
    # borran las filas de las cuentas anteriores para que no le lleguen avisos ajenos.
    for other in PushSubscription.query.filter(PushSubscription.endpoint == endpoint,
                                               PushSubscription.user_id != user.id).all():
        if (secrets.compare_digest(other.p256dh.encode(), p256dh.encode())
                and secrets.compare_digest(other.auth.encode(), auth.encode())):
            db.session.delete(other)
    subscription = PushSubscription.query.filter_by(endpoint=endpoint, user_id=user.id).first()
    if subscription:
        subscription.p256dh, subscription.auth = p256dh, auth
    else:
        db.session.add(PushSubscription(user_id=user.id, endpoint=endpoint, p256dh=p256dh, auth=auth))
    try:
        db.session.commit()
    except IntegrityError:  # Dos pedidos iguales al mismo tiempo: ya quedó guardada.
        db.session.rollback()
    return jsonify({'success': True}), 201


@app.route('/api/push/subscriptions', methods=['DELETE'])
@jwt_required()
def delete_push_subscription():
    user = get_authenticated_user()
    endpoint = str((request.get_json(silent=True) or {}).get('endpoint') or '').strip()
    if user and endpoint:
        PushSubscription.query.filter_by(endpoint=endpoint, user_id=user.id).delete()
        db.session.commit()
    return jsonify({'success': True})


@app.route('/api/profile', methods=['PUT'])
@jwt_required()
def update_profile():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    data = request.json
    
    if user:
        if 'name' in data: user.name = data['name']
        if 'last_name' in data: user.last_name = data['last_name']
        if 'current_weight' in data: user.current_weight = data['current_weight']
        if 'target_weight' in data: user.target_weight = data['target_weight']
        if 'height' in data: user.height = data['height']
        
        db.session.commit()
        return jsonify({'success': True, 'user': {
            'id': user.id,
            'name': user.name,
            'email': user.email
        }})
    
    return jsonify({'error': 'Usuario no encontrado'}), 404


@app.route('/api/profile/change-password', methods=['POST'])
@jwt_required()
def change_password():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    data = request.json or {}

    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    current_password = data.get('current_password') or ''
    new_password = data.get('new_password') or ''
    confirm_password = data.get('confirm_password') or ''

    if not current_password or not new_password or not confirm_password:
        return build_error_response('Completá todos los campos de contraseña', 400, 'validation_error')

    password_error = validate_new_password(new_password)
    if password_error:
        return build_error_response(password_error, 400, 'validation_error')

    if new_password != confirm_password:
        return build_error_response('La confirmación no coincide con la nueva contraseña', 400, 'validation_error')

    if not bcrypt.check_password_hash(user.password, current_password):
        return build_error_response('La contraseña actual es incorrecta', 400, 'validation_error')

    if bcrypt.check_password_hash(user.password, new_password):
        return build_error_response('La nueva contraseña debe ser distinta a la actual', 400, 'validation_error')

    user.password = bcrypt.generate_password_hash(new_password).decode('utf-8')
    user.password_by_staff = False
    # Cierra las otras sesiones; este dispositivo sigue con el token nuevo.
    revoke_sessions(user)
    create_audit_log('password_changed', 'user', user.id, actor_user_id=user.id)
    db.session.commit()

    return jsonify({'success': True, 'message': 'Contraseña actualizada correctamente', 'token': issue_token(user)})


@app.route('/api/dashboard', methods=['GET'])
@jwt_required()
def get_dashboard():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    
    today_logs = WorkoutLog.query.filter_by(user_id=user_id, date=datetime.now().date()).all()
    total_duration = sum(log.duration_minutes or 0 for log in today_logs)
    total_calories = sum(log.calories_burned or 0 for log in today_logs)
    
    week_logs = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        WorkoutLog.date >= datetime.now().date() - timedelta(days=7)
    ).all()
    
    month_logs = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        WorkoutLog.date >= datetime.now().date() - timedelta(days=30)
    ).all()
    
    weight_change = None
    progress_records = Progress.query.filter(
        Progress.user_id == user_id
    ).order_by(Progress.date.desc()).limit(2).all()
    
    if len(progress_records) >= 2 and user.current_weight:
        weight_change = user.current_weight - progress_records[-1].weight
    
    upcoming_classes = Schedule.query.filter(
        Schedule.user_id == user_id,
        Schedule.date >= datetime.now()
    ).order_by(Schedule.date).limit(3).all()
    
    return jsonify({
        'today': {
            'duration_minutes': total_duration,
            'calories_burned': total_calories
        },
        'weekly': {
            'workouts': len(week_logs),
            'days_active': len(set(log.date for log in week_logs))
        },
        'monthly': {
            'workouts': len(month_logs),
            'weight_change': weight_change
        },
        'upcoming_classes': [{
            'id': c.id,
            'class_type': c.class_type,
            'instructor': c.instructor,
            'date': c.date.isoformat() if c.date else None,
            'room': c.room,
            'status': c.status
        } for c in upcoming_classes],
        'user': {
            'name': user.name,
            'plan': user.plan,
            'plan_status': user.plan_status,
            'plan_end_date': user.plan_end_date.isoformat() if user.plan_end_date else None
        }
    })


@app.route('/api/routines', methods=['GET'])
@jwt_required()
def get_routines():
    user_id = int(get_jwt_identity())
    routines = Routine.query.filter_by(user_id=user_id).all()
    
    return jsonify({
        'routines': [{
            'id': r.id,
            'name': r.name,
            'muscle_group': r.muscle_group,
            'exercises': r.exercises,
            'created_at': r.created_at.isoformat() if r.created_at else None
        } for r in routines]
    })


@app.route('/api/routines', methods=['POST'])
@jwt_required()
def create_routine():
    user_id = int(get_jwt_identity())
    data = request.json
    
    routine = Routine(
        user_id=user_id,
        name=data.get('name'),
        muscle_group=data.get('muscle_group'),
        exercises=data.get('exercises', [])
    )
    
    db.session.add(routine)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'routine': {
            'id': routine.id,
            'name': routine.name,
            'muscle_group': routine.muscle_group,
            'exercises': routine.exercises
        }
    }), 201


@app.route('/api/routines/<int:routine_id>', methods=['PUT'])
@jwt_required()
def update_routine(routine_id):
    user_id = int(get_jwt_identity())
    routine = Routine.query.filter_by(id=routine_id, user_id=user_id).first()
    data = request.json
    
    if routine:
        if 'name' in data: routine.name = data['name']
        if 'muscle_group' in data: routine.muscle_group = data['muscle_group']
        if 'exercises' in data: routine.exercises = data['exercises']
        
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'error': 'Rutina no encontrada'}), 404


@app.route('/api/routines/<int:routine_id>', methods=['DELETE'])
@jwt_required()
def delete_routine(routine_id):
    user_id = int(get_jwt_identity())
    routine = Routine.query.filter_by(id=routine_id, user_id=user_id).first()
    
    if routine:
        db.session.delete(routine)
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'error': 'Rutina no encontrada'}), 404


@app.route('/api/workouts', methods=['GET'])
@jwt_required()
def get_workouts():
    user_id = int(get_jwt_identity())
    days = request.args.get('days', 7, type=int)
    
    since_date = datetime.now().date() - timedelta(days=days)
    
    logs = WorkoutLog.query.filter(
        WorkoutLog.user_id == user_id,
        WorkoutLog.date >= since_date
    ).order_by(WorkoutLog.date.desc()).all()
    
    return jsonify({
        'workouts': [{
            'id': w.id,
            'date': w.date.isoformat() if w.date else None,
            'routine_id': w.routine_id,
            'duration_minutes': w.duration_minutes,
            'calories_burned': w.calories_burned,
            'exercises_completed': w.exercises_completed,
            'notes': w.notes
        } for w in logs]
    })


@app.route('/api/workouts', methods=['POST'])
@jwt_required()
def log_workout():
    user_id = int(get_jwt_identity())
    data = request.json
    
    workout = WorkoutLog(
        user_id=user_id,
        routine_id=data.get('routine_id'),
        date=datetime.strptime(data.get('date'), '%Y-%m-%d').date() if data.get('date') else datetime.now().date(),
        duration_minutes=data.get('duration_minutes'),
        calories_burned=data.get('calories_burned'),
        exercises_completed=data.get('exercises_completed', []),
        notes=data.get('notes')
    )
    
    db.session.add(workout)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'workout': {
            'id': workout.id,
            'date': workout.date.isoformat() if workout.date else None
        }
    }), 201


@app.route('/api/progress', methods=['GET'])
@jwt_required()
def get_progress():
    user_id = int(get_jwt_identity())
    days = request.args.get('days', 30, type=int)
    
    since_date = datetime.now().date() - timedelta(days=days)
    
    progress_records = Progress.query.filter(
        Progress.user_id == user_id,
        Progress.date >= since_date
    ).order_by(Progress.date).all()
    
    return jsonify({
        'progress': [{
            'id': p.id,
            'date': p.date.isoformat() if p.date else None,
            'weight': p.weight,
            'body_fat': p.body_fat,
            'notes': p.notes
        } for p in progress_records]
    })


@app.route('/api/progress', methods=['POST'])
@jwt_required()
def log_progress():
    user_id = int(get_jwt_identity())
    data = request.json
    
    progress = Progress(
        user_id=user_id,
        date=datetime.strptime(data.get('date'), '%Y-%m-%d').date() if data.get('date') else datetime.now().date(),
        weight=data.get('weight'),
        body_fat=data.get('body_fat'),
        notes=data.get('notes')
    )
    
    user = User.query.get(user_id)
    if user and data.get('weight'):
        user.current_weight = data['weight']
    
    db.session.add(progress)
    db.session.commit()
    
    return jsonify({'success': True}), 201


@app.route('/api/schedules', methods=['GET'])
@jwt_required()
def get_schedules():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    now_local = local_now()
    history_since_local = now_local - timedelta(days=180)
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=user.gym_settings_id)}

    schedules = []

    legacy_schedules = Schedule.query.filter(
        Schedule.user_id == user.id,
        Schedule.date >= history_since_local
    ).order_by(Schedule.date).all()

    for schedule in legacy_schedules:
        schedule_date = schedule.date
        segment = 'history' if schedule_date and schedule_date < now_local else 'upcoming'
        derived_status = schedule.status or 'confirmed'
        if segment == 'history' and derived_status == 'confirmed':
            derived_status = 'consumido'

        schedules.append({
            'id': schedule.id,
            'class_type': schedule.class_type,
            'instructor': schedule.instructor,
            'date': schedule_date.isoformat() if schedule_date else None,
            'room': schedule.room,
            'status': derived_status,
            'segment': segment,
            'source': 'legacy_schedule',
            '_key': f'legacy:{schedule.id}',
            '_priority': 0,
        })

    member_bookings = db.session.query(ClassBooking, ClassSession).join(
        ClassSession, ClassBooking.session_id == ClassSession.id
    ).filter(
        ClassBooking.user_id == user.id,
        ClassSession.starts_at >= history_since_local,
        ClassBooking.status.in_(['confirmed', 'waitlist'])
    ).all()

    for booking, session in member_bookings:
        session_date = session.starts_at
        segment = 'history' if session_date and session_date < now_local else 'upcoming'
        derived_status = booking.status
        if segment == 'history' and booking.status == 'confirmed':
            derived_status = 'consumido'

        rank = 2 if booking.status == 'confirmed' else 1
        schedules.append({
            'id': booking.id,
            'class_type': session.class_type,
            'instructor': session.instructor,
            'date': session_date.isoformat() if session_date else None,
            'room': session.room,
            'status': derived_status,
            'segment': segment,
            'source': 'member_booking',
            '_key': f'session:{session.id}',
            'session_id': session.id,
            'refund_on_cancel': should_refund_credit_on_cancel(session),
            'branch_name': branch_names.get(session.branch_id),
            '_priority': rank,
        })

    public_bookings = db.session.query(PublicClassBooking, ClassSession).join(
        ClassSession, PublicClassBooking.session_id == ClassSession.id
    ).filter(
        PublicClassBooking.client_email == user.email,
        ClassSession.starts_at >= history_since_local,
        PublicClassBooking.status.in_(['confirmed', 'waitlist'])
    ).all()

    for booking, session in public_bookings:
        session_date = session.starts_at
        segment = 'history' if session_date and session_date < now_local else 'upcoming'
        derived_status = booking.status
        if segment == 'history' and booking.status == 'confirmed':
            derived_status = 'consumido'

        rank = 1 if booking.status == 'confirmed' else 0
        schedules.append({
            'id': booking.id,
            'class_type': session.class_type,
            'instructor': session.instructor,
            'date': session_date.isoformat() if session_date else None,
            'room': session.room,
            'status': derived_status,
            'segment': segment,
            'source': 'public_booking',
            '_key': f'session:{session.id}',
            'session_id': session.id,
            'refund_on_cancel': should_refund_credit_on_cancel(session),
            'branch_name': branch_names.get(session.branch_id),
            '_priority': rank,
        })

    deduped = {}
    for schedule in schedules:
        key = schedule.get('_key')
        existing = deduped.get(key)
        if not existing or schedule.get('_priority', 0) > existing.get('_priority', 0):
            deduped[key] = schedule

    normalized = list(deduped.values())
    upcoming = [item for item in normalized if item.get('segment') == 'upcoming']
    history = [item for item in normalized if item.get('segment') == 'history']

    upcoming.sort(key=lambda item: item.get('date') or '')
    history.sort(key=lambda item: item.get('date') or '', reverse=True)

    def to_payload(item):
        return {
            'id': item.get('id'),
            'class_type': item.get('class_type'),
            'instructor': item.get('instructor'),
            'date': item.get('date'),
            'room': item.get('room'),
            'status': item.get('status'),
            'segment': item.get('segment'),
            'source': item.get('source'),
            'branch_name': item.get('branch_name'),
            'session_id': item.get('session_id'),
            'refund_on_cancel': item.get('refund_on_cancel'),
        }

    return jsonify({
        'schedules': [to_payload(item) for item in upcoming],
        'upcoming_schedules': [to_payload(item) for item in upcoming],
        'history_schedules': [to_payload(item) for item in history],
    })


@app.route('/api/schedules', methods=['POST'])
@jwt_required()
def book_class():
    user_id = int(get_jwt_identity())
    data = request.json

    replay, idempotency_key = replay_idempotent_response('/api/schedules', user_id)
    if replay:
        return replay

    class_type = data.get('class_type') if data else None
    raw_date = data.get('date') if data else None
    if not class_type or not raw_date:
        return build_error_response('Datos incompletos para reservar clase', 400, 'validation_error')

    try:
        parsed_date = datetime.fromisoformat(raw_date.replace('Z', '+00:00'))
    except Exception:
        return build_error_response('Formato de fecha inválido', 400, 'validation_error')

    existing_schedule = Schedule.query.filter_by(
        user_id=user_id,
        class_type=class_type,
        date=parsed_date,
        status='confirmed'
    ).first()
    if existing_schedule:
        payload = {
            'success': True,
            'duplicate': True,
            'message': 'Ya tenías una reserva confirmada para esta clase',
            'schedule': {
                'id': existing_schedule.id,
                'class_type': existing_schedule.class_type,
                'date': existing_schedule.date.isoformat() if existing_schedule.date else None
            }
        }
        store_idempotent_response(idempotency_key, '/api/schedules', user_id, payload, 200)
        db.session.commit()
        return jsonify(payload), 200
    
    schedule = Schedule(
        user_id=user_id,
        class_type=class_type,
        instructor=data.get('instructor'),
        date=parsed_date,
        room=data.get('room'),
        status='confirmed'
    )
    
    db.session.add(schedule)
    db.session.commit()
    
    payload = {
        'success': True,
        'schedule': {
            'id': schedule.id,
            'class_type': schedule.class_type,
            'date': schedule.date.isoformat() if schedule.date else None
        }
    }

    store_idempotent_response(idempotency_key, '/api/schedules', user_id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/schedules/<int:schedule_id>', methods=['DELETE'])
@jwt_required()
def cancel_booking(schedule_id):
    user_id = int(get_jwt_identity())
    schedule = Schedule.query.filter_by(id=schedule_id, user_id=user_id).first()
    
    if schedule:
        db.session.delete(schedule)
        db.session.commit()
        return jsonify({'success': True})
    
    return build_error_response('Reserva no encontrada', 404, 'not_found')


@app.route('/api/v1/operations/class-sessions', methods=['POST'])
@jwt_required()
def create_class_session():
    user, forbidden = get_role_or_403({'admin'})
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(user)
    if not gym_settings:
        return build_error_response('No se encontró configuración de gimnasio para el admin', 400, 'validation_error')

    data = request.json or {}
    starts_at = parse_iso_datetime(data.get('starts_at'))
    capacity = data.get('capacity', 15)
    repeat_weekly = parse_bool(data.get('repeat_weekly'))
    is_active = not parse_bool(data.get('disabled'))
    if 'is_active' in data:
        is_active = parse_bool(data.get('is_active'))

    if not data.get('class_type') or not data.get('instructor') or not starts_at or not data.get('room'):
        return build_error_response('Datos incompletos para crear la clase', 400, 'validation_error')

    if not isinstance(capacity, int) or capacity <= 0:
        return build_error_response('Capacidad inválida', 400, 'validation_error')
    branch_id, branch_error = resolve_branch_id(gym_settings.id, data.get('branch_id'))
    if branch_error:
        return build_error_response(branch_error, 400, 'validation_error')

    recurrence_rule = None
    if repeat_weekly:
        recurrence_rule = ClassRecurrenceRule(
            gym_settings_id=gym_settings.id,
            class_type=data.get('class_type'),
            instructor=data.get('instructor'),
            room=data.get('room'),
            capacity=capacity,
            branch_id=branch_id,
            anchor_starts_at=starts_at,
            is_active=bool(is_active),
            created_by=user.id,
        )
        db.session.add(recurrence_rule)
        db.session.commit()

    session = ClassSession(
        class_type=data.get('class_type'),
        instructor=data.get('instructor'),
        starts_at=starts_at,
        room=data.get('room'),
        capacity=capacity,
        is_active=bool(is_active),
        recurrence_id=recurrence_rule.id if recurrence_rule else None,
        created_by=user.id,
        gym_settings_id=gym_settings.id,
        branch_id=branch_id,
    )
    db.session.add(session)
    db.session.commit()
    create_audit_log('class_session_created', 'class_session', session.id, actor_user_id=user.id, detail=f'repeat_weekly={repeat_weekly}')
    db.session.commit()

    created_series = 0
    if recurrence_rule and recurrence_rule.is_active:
        before = ClassSession.query.filter_by(recurrence_id=recurrence_rule.id).count()
        materialize_recurring_class_sessions(gym_settings.id, 84)
        after = ClassSession.query.filter_by(recurrence_id=recurrence_rule.id).count()
        created_series = max(after - before, 0)

    return jsonify({
        'success': True,
        'session': {
            'id': session.id,
            'class_type': session.class_type,
            'instructor': session.instructor,
            'starts_at': session.starts_at.isoformat(),
            'room': session.room,
            'capacity': session.capacity,
            'is_active': bool(session.is_active),
            'recurrence_id': session.recurrence_id,
        },
        'series': {
            'enabled': bool(recurrence_rule is not None),
            'created_count': int(created_series),
            'horizon_days': 84,
        } if recurrence_rule else None,
    }), 201


@app.route('/api/v1/operations/class-sessions', methods=['GET'])
@jwt_required()
def list_class_sessions():
    limit = request.args.get('limit', 50, type=int)
    user = get_authenticated_user()
    gym_settings = get_gym_settings_for_user(user)

    if gym_settings:
        # Keep a rolling window of upcoming recurring sessions for admin screens.
        materialize_recurring_class_sessions(gym_settings.id, 84)

    query = ClassSession.query.filter(ClassSession.starts_at >= local_now())
    if gym_settings:
        query = query.filter(ClassSession.gym_settings_id == gym_settings.id)

    if user and user.role != 'admin':
        branch_filter = visible_branch_filter(user, gym_settings)
        if branch_filter is not None:
            query = query.filter(branch_filter)

    sessions = query.order_by(ClassSession.starts_at).limit(limit).all()
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)} if gym_settings else {}

    payload = []
    for session in sessions:
        confirmed_count = ClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        member_waitlist_count = ClassBooking.query.filter_by(session_id=session.id, status='waitlist').count()
        public_confirmed_count = PublicClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        public_waitlist_count = PublicClassBooking.query.filter_by(session_id=session.id, status='waitlist').count()
        payload.append({
            'id': session.id,
            'class_type': session.class_type,
            'instructor': session.instructor,
            'starts_at': session.starts_at.isoformat(),
            'room': session.room,
            'branch_id': session.branch_id,
            'branch_name': branch_names.get(session.branch_id),
            'capacity': session.capacity,
            'is_active': bool(getattr(session, 'is_active', True)),
            'recurrence_id': session.recurrence_id,
            'spots_available': max(session.capacity - confirmed_count - public_confirmed_count, 0),
            'waitlist_count': member_waitlist_count + public_waitlist_count,
        })

    return jsonify({'sessions': payload})


def _get_session_for_admin(session_id, allow_staff=False):
    """Devuelve (admin, clase, None) o (None, None, respuesta_error). 404 también para clases de otro gimnasio
    (o de otra sucursal, para recepción limitada a la suya)."""
    admin_user, forbidden = require_admin_or_403(allow_staff=allow_staff)
    if forbidden:
        return None, None, forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    session = db.session.get(ClassSession, session_id)
    if (not session or session.gym_settings_id != gym_settings.id
            or not staff_sees_branch(admin_user, gym_settings, session.branch_id)):
        return None, None, build_error_response('Clase no encontrada', 404, 'not_found')
    return admin_user, session, None


@app.route('/api/v1/operations/class-sessions/<int:session_id>', methods=['PUT'])
@jwt_required()
def update_class_session(session_id):
    user, session, error = _get_session_for_admin(session_id)
    if error:
        return error
    gym_settings = get_gym_settings_for_user(user)

    data = request.json or {}
    starts_at = parse_iso_datetime(data.get('starts_at'))
    capacity = data.get('capacity')
    is_active = parse_bool(data.get('is_active')) if 'is_active' in data else bool(getattr(session, 'is_active', True))

    if not data.get('class_type') or not data.get('instructor') or not starts_at or not data.get('room'):
        return build_error_response('Datos incompletos para editar la clase', 400, 'validation_error')

    # For recurring series, keep the anchor datetime stable from this edit screen.
    if session.recurrence_id and starts_at and session.starts_at and starts_at != session.starts_at:
        return build_error_response('No podés cambiar la fecha/hora de una clase recurrente desde esta edición. Creá otra serie o detené la repetición y recreala.', 400, 'validation_error')

    if not isinstance(capacity, int) or capacity <= 0:
        return build_error_response('Capacidad inválida', 400, 'validation_error')

    if session.recurrence_id:
        # Ensure the new capacity can accommodate existing confirmations across the series horizon.
        future_sessions = ClassSession.query.filter(
            ClassSession.recurrence_id == session.recurrence_id,
            ClassSession.starts_at >= session.starts_at,
        ).all()
        for future in future_sessions:
            confirmed_count = ClassBooking.query.filter_by(session_id=future.id, status='confirmed').count()
            public_confirmed = PublicClassBooking.query.filter_by(session_id=future.id, status='confirmed').count()
            if capacity < (confirmed_count + public_confirmed):
                return build_error_response('La capacidad no puede ser menor a las reservas confirmadas actuales (serie)', 400, 'validation_error')
    else:
        confirmed_count = ClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        public_confirmed = PublicClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        total_confirmed = confirmed_count + public_confirmed
        if capacity < total_confirmed:
            return build_error_response('La capacidad no puede ser menor a las reservas confirmadas actuales', 400, 'validation_error')

    branch_id = session.branch_id
    if 'branch_id' in data:
        branch_id, branch_error = resolve_branch_id(gym_settings.id, data.get('branch_id'))
        if branch_error:
            return build_error_response(branch_error, 400, 'validation_error')
        if session.branch_id and branch_id != session.branch_id:
            affected = [session.id]
            if session.recurrence_id:
                affected = [row.id for row in ClassSession.query.with_entities(ClassSession.id).filter(
                    ClassSession.recurrence_id == session.recurrence_id, ClassSession.starts_at >= session.starts_at)]
            if any(model.query.filter(model.session_id.in_(affected)).first() for model in (ClassBooking, PublicClassBooking)):
                return build_error_response('La clase tiene reservas: no se puede pasar a otra sucursal', 409, 'conflict')

    session.branch_id = branch_id
    session.class_type = data.get('class_type')
    session.instructor = data.get('instructor')
    session.starts_at = starts_at
    session.room = data.get('room')
    session.capacity = capacity
    session.is_active = bool(is_active)
    if not session.gym_settings_id and gym_settings:
        session.gym_settings_id = gym_settings.id

    # If this session belongs to a recurring series, apply edits to the series moving forward.
    if session.recurrence_id:
        rule = ClassRecurrenceRule.query.get(int(session.recurrence_id))
        # Solo si se activa o desactiva la serie: si no, editarla revivía las fechas suspendidas.
        active_changed = not rule or bool(rule.is_active) != bool(session.is_active)
        if rule:
            rule.class_type = session.class_type
            rule.instructor = session.instructor
            rule.room = session.room
            rule.branch_id = session.branch_id
            rule.capacity = session.capacity
            rule.is_active = bool(session.is_active)

        db.session.query(ClassSession).filter(
            ClassSession.recurrence_id == session.recurrence_id,
            ClassSession.starts_at >= session.starts_at,
        ).update({
            'class_type': session.class_type,
            'instructor': session.instructor,
            'room': session.room,
            'branch_id': session.branch_id,
            'capacity': session.capacity,
            **({'is_active': bool(session.is_active)} if active_changed else {}),
        }, synchronize_session=False)

    db.session.commit()
    create_audit_log('class_session_updated', 'class_session', session.id, actor_user_id=user.id)
    db.session.commit()

    return jsonify({
        'success': True,
        'session': {
            'id': session.id,
            'class_type': session.class_type,
            'instructor': session.instructor,
            'starts_at': session.starts_at.isoformat(),
            'room': session.room,
            'capacity': session.capacity,
            'is_active': bool(getattr(session, 'is_active', True)),
            'recurrence_id': session.recurrence_id,
        }
    })


@app.route('/api/v1/operations/class-sessions/<int:session_id>', methods=['DELETE'])
@jwt_required()
def delete_class_session(session_id):
    """Elimina la clase y devuelve las clases a los anotados.

    En una serie semanal detiene la repetición desde esa fecha; con ?scope=single suspende solo esa fecha.
    Recepción puede suspender una fecha, pero no detener una serie.
    """
    user, session, error = _get_session_for_admin(session_id, allow_staff=True)
    if error:
        return error
    single = request.args.get('scope') == 'single'
    if user.role == STAFF_ROLE and session.recurrence_id and not single:
        return build_error_response('Recepción solo puede suspender una fecha de la clase', 403, 'forbidden')
    if session.starts_at <= local_now():
        return build_error_response('La clase ya empezó: no se puede eliminar', 400, 'validation_error')

    affected = release_session_bookings(session)
    if session.recurrence_id and single:
        # Se conserva la fila inactiva: si se borrara, la serie la volvería a generar.
        session.is_active = False
    else:
        if session.recurrence_id:
            rule = db.session.get(ClassRecurrenceRule, int(session.recurrence_id))
            if rule:
                rule.is_active = False
            later = ClassSession.query.filter(
                ClassSession.recurrence_id == session.recurrence_id,
                ClassSession.starts_at > session.starts_at,
            ).order_by(ClassSession.starts_at).all()
            for item in later:
                affected += release_session_bookings(item)
                item.is_active = False
        db.session.delete(session)

    refunded = sum(1 for item in affected if item['credit_refunded'])
    create_audit_log(
        'class_session_suspended' if single else 'class_session_deleted',
        'class_session',
        session_id,
        actor_user_id=user.id,
        detail=f'bookings_released={len(affected)};credits_refunded={refunded}',
    )
    db.session.commit()
    return jsonify({'success': True, 'affected': affected, 'credits_refunded': refunded})


@app.route('/api/v1/operations/class-sessions/<int:session_id>/book', methods=['POST'])
@jwt_required()
def book_class_session_v1(session_id):
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    replay, idempotency_key = replay_idempotent_response('/api/v1/operations/class-sessions/book', user.id)
    if replay:
        return replay

    session = lock_for_booking(ClassSession, session_id)
    if not session:
        return build_error_response('Clase no encontrada', 404, 'not_found')

    if getattr(session, 'is_active', True) is False:
        return build_error_response('La clase está deshabilitada', 400, 'validation_error')
    if session.starts_at <= local_now():
        return build_error_response('La clase ya empezó', 400, 'validation_error')

    user_gym = get_gym_settings_for_user(user)
    if not user_gym or session.gym_settings_id != user_gym.id:
        return build_error_response('No podés reservar una clase de otro gimnasio', 403, 'forbidden')

    existing = find_session_booking(session_id, user)
    if existing:
        payload = {
            'success': True,
            'duplicate': True,
            'booking': {
                'id': existing.id,
                'session_id': existing.session_id,
                'status': existing.status,
                'waitlist_position': existing.waitlist_position,
            }
        }
        store_idempotent_response(idempotency_key, '/api/v1/operations/class-sessions/book', user.id, payload, 200)
        db.session.commit()
        return jsonify(payload), 200

    user = lock_for_booking(User, user.id)
    class_date = session.starts_at.date()
    rule_error = get_branch_error(user, session) or get_booking_error(user, class_date)
    if rule_error:
        return build_error_response(rule_error, 400, 'validation_error')
    if confirmed_bookings_count(session_id) < session.capacity:
        _error, source = consume_user_class_credit(user, class_date)
        booking = ClassBooking(session_id=session_id, user_id=user.id, status='confirmed', credit_source=source)
    else:
        waitlist_position = ClassBooking.query.filter_by(session_id=session_id, status='waitlist').count() + 1
        booking = ClassBooking(
            session_id=session_id,
            user_id=user.id,
            status='waitlist',
            waitlist_position=waitlist_position,
        )

    db.session.add(booking)
    create_audit_log('class_session_booked', 'class_booking', actor_user_id=user.id, detail=f'session_id={session_id};status={booking.status}')
    db.session.commit()

    payload = {
        'success': True,
        'booking': {
            'id': booking.id,
            'session_id': booking.session_id,
            'status': booking.status,
            'waitlist_position': booking.waitlist_position,
        }
    }
    store_idempotent_response(idempotency_key, '/api/v1/operations/class-sessions/book', user.id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/v1/operations/class-sessions/<int:session_id>/book', methods=['DELETE'])
@jwt_required()
def cancel_class_session_booking_v1(session_id):
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    session = lock_for_booking(ClassSession, session_id)
    booking = find_session_booking(session_id, user) if session else None
    if not booking:
        return build_error_response('Reserva no encontrada', 404, 'not_found')
    return _cancel_own_booking(user, booking, session, 'class_session_booking_cancelled')


def _cancel_own_booking(user, booking, session, action):
    if session and session.starts_at <= local_now():
        return build_error_response('La clase ya empezó: no se puede cancelar', 400, 'validation_error')
    user = lock_for_booking(User, user.id)
    booking_id, was_confirmed, credit_source = booking.id, booking.status == 'confirmed', booking.credit_source
    db.session.delete(booking)
    db.session.flush()

    refunded = False
    if was_confirmed and should_refund_credit_on_cancel(session):
        refund_user_class_credit(user, session.starts_at.date(), credit_source)
        refunded = True
    if was_confirmed and session:
        notify_spot_freed(session, promote_next_waitlist_for_session(session.id), freed_by=user.id)

    create_audit_log(
        action,
        'class_booking',
        entity_id=booking_id,
        actor_user_id=user.id,
        detail=f'session_id={session.id if session else None};credit_refunded={refunded}',
    )
    db.session.commit()
    return jsonify({'success': True, 'credit_refunded': refunded, 'was_confirmed': was_confirmed})


# --- Turnos desde la computadora (gimnasio) ---

@app.route('/api/v1/admin/spot-offers', methods=['GET'])
@jwt_required()
def list_spot_offers():
    """Lugares libres en clases con demanda (hoy y mañana) y a quién conviene ofrecérselos por WhatsApp."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    now = local_now()
    today = now.date()
    materialize_recurring_class_sessions(gym_settings.id, 84)
    sessions = ClassSession.query.filter(
        ClassSession.gym_settings_id == gym_settings.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= now + recovery_rules.OFFER_MIN_LEAD,
        ClassSession.starts_at < datetime.combine(today + timedelta(days=2), datetime.min.time()),
    ).order_by(ClassSession.starts_at, ClassSession.id).all()

    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    offers = []
    for session in sessions:
        if not staff_sees_branch(admin_user, gym_settings, session.branch_id) or not session.capacity:
            continue
        booked = confirmed_bookings_count(session.id)
        # Solo clases con demanda (al menos la mitad ocupada): una clase vacía no necesita que se la ofrezca.
        if booked >= session.capacity or booked * 2 < session.capacity:
            continue
        branch_name = branch_names.get(session.branch_id)
        offers.append({
            'session_id': session.id,
            'class_type': session.class_type,
            'starts_at': session.starts_at.isoformat(),
            'branch_name': branch_name,
            'free': session.capacity - booked,
            'capacity': session.capacity,
            'candidates': [{
                'member_id': c['user_id'],
                'name': f"{c['member'].name} {c['member'].last_name or ''}".strip(),
                'usual': c['usual'],
                'classes_left': c['classes_left'],
                'whatsapp': whatsapp_number(c['member'].phone),
                'message': recovery_rules.whatsapp_offer_text(
                    c['member'].name, session.class_type, session.starts_at, today, gym_settings.gym_name or BRAND_NAME,
                    branch_name),
            } for c in spot_candidates(session, gym_settings, limit=3, today=today,
                                       branch_limit=staff_branch_id(admin_user, gym_settings))],
        })
        if len(offers) >= 8:
            break
    db.session.rollback()  # Solo lectura: no guardar lo que la consulta haya normalizado al pasar.
    return jsonify({'success': True, 'offers': offers})


@app.route('/api/v1/admin/class-sessions', methods=['GET'])
@jwt_required()
def list_day_classes_for_admin():
    """Clases de un día con sus anotados y la lista de espera."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    raw_day = request.args.get('date')
    day = parse_iso_date(raw_day) if raw_day else local_now().date()
    if not day:
        return build_error_response('Fecha inválida', 400, 'validation_error')
    materialize_recurring_class_sessions(gym_settings.id, 84)

    start = datetime.combine(day, datetime.min.time())
    sessions = ClassSession.query.filter(
        ClassSession.gym_settings_id == gym_settings.id,
        ClassSession.is_active.is_(True),
        ClassSession.starts_at >= start,
        ClassSession.starts_at < start + timedelta(days=1),
    ).order_by(ClassSession.starts_at, ClassSession.id).all()
    sessions = [item for item in sessions if staff_sees_branch(admin_user, gym_settings, item.branch_id)]
    ids = [item.id for item in sessions]

    member_rows = ClassBooking.query.filter(ClassBooking.session_id.in_(ids)).all()
    public_rows = PublicClassBooking.query.filter(PublicClassBooking.session_id.in_(ids)).all()
    users = User.query.filter(db.or_(
        User.id.in_([b.user_id for b in member_rows]),
        User.email.in_([b.client_email for b in public_rows]),
    )).all()
    refresh_class_credits(users)
    by_id = {u.id: u for u in users}
    by_email = {u.email: u for u in users if u.email}

    by_session = {}
    rows = [('member', b, by_id.get(b.user_id)) for b in member_rows]
    rows += [('public', b, by_email.get(b.client_email)) for b in public_rows]
    rows.sort(key=lambda row: (row[1].created_at or datetime.min, row[1].id))
    for kind, booking, member in rows:
        by_session.setdefault(booking.session_id, []).append({
            'id': booking.id,
            'kind': kind,
            'status': booking.status,
            'member_id': member.id if member else None,
            'name': f"{member.name} {member.last_name or ''}".strip() if member else booking.client_name,
            'phone': (member.phone if member else None) or getattr(booking, 'client_phone', None),
            'unlimited': user_has_unlimited_classes(member, day) if member else False,
            'classes_left': int(member.class_credits or 0) if member else None,
            'uses_class': booking.credit_source != 'free',
            'attended': booking.attended,
            'whatsapp': whatsapp_number((member.phone if member else None) or getattr(booking, 'client_phone', None)),
        })

    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    now = local_now()
    payload = [{
        'id': item.id,
        'class_type': item.class_type,
        'instructor': item.instructor,
        'room': item.room,
        'starts_at': item.starts_at.isoformat(),
        'started': item.starts_at <= now,
        'refund_by_rule': should_refund_credit_on_cancel(item),
        'recurrence_id': item.recurrence_id,
        'branch_id': item.branch_id,
        'branch_name': branch_names.get(item.branch_id),
        'capacity': item.capacity,
        'bookings': [b for b in by_session.get(item.id, []) if b['status'] == 'confirmed'],
        'waitlist': [b for b in by_session.get(item.id, []) if b['status'] == 'waitlist'],
    } for item in sessions]
    db.session.commit()
    return jsonify({'date': day.isoformat(), 'today': now.date().isoformat(), 'sessions': payload})


@app.route('/api/v1/admin/class-sessions/<int:session_id>/bookings', methods=['POST'])
@jwt_required()
def book_class_for_member(session_id):
    admin_user, session, error = _get_session_for_admin(session_id, allow_staff=True)
    if error:
        return error
    endpoint = f'/api/v1/admin/class-sessions/{session_id}/bookings'
    replay, idempotency_key = replay_idempotent_response(endpoint, admin_user.id)
    if replay:
        return replay
    member_id = (request.get_json(silent=True) or {}).get('member_id')
    if not isinstance(member_id, int) or isinstance(member_id, bool):
        return build_error_response('Elegí un alumno', 400, 'validation_error')
    _admin, member, error = _get_member_for_admin(member_id)
    if error:
        return error

    session = lock_for_booking(ClassSession, session_id)
    if not session or session.is_active is False:
        return build_error_response('La clase ya no está disponible', 409, 'conflict')
    now = local_now()
    class_date = session.starts_at.date()
    # El mismo día se puede anotar a quien llegó con la clase empezada.
    if class_date < now.date():
        return build_error_response('La clase es de un día anterior', 400, 'validation_error')
    member = lock_for_booking(User, member.id)
    if find_session_booking(session_id, member):
        return build_error_response('El alumno ya está anotado en esta clase', 409, 'conflict')
    reason = get_branch_error(member, session) or get_booking_error(member, class_date)
    if reason:
        return build_error_response(f'No se puede anotar. Motivo que ve el alumno: «{reason}»', 400, 'validation_error')

    booking = ClassBooking(session_id=session_id, user_id=member.id, status='confirmed')
    if confirmed_bookings_count(session_id) < session.capacity:
        _error, booking.credit_source = consume_user_class_credit(member, class_date)
    elif session.starts_at <= now:
        return build_error_response('La clase está completa', 409, 'conflict')
    else:
        booking.status = 'waitlist'
        booking.waitlist_position = ClassBooking.query.filter_by(session_id=session_id, status='waitlist').count() + 1
    db.session.add(booking)
    db.session.flush()
    create_audit_log('class_booked_by_gym', 'class_booking', entity_id=booking.id, actor_user_id=admin_user.id,
                     detail=f'session_id={session_id};user_id={member.id};status={booking.status}')
    payload = {'success': True, 'booking': {
        'id': booking.id, 'kind': 'member', 'session_id': session_id, 'member_id': member.id, 'status': booking.status}}
    store_idempotent_response(idempotency_key, endpoint, admin_user.id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/v1/admin/class-sessions/<int:session_id>/bookings/<kind>/<int:booking_id>/attendance', methods=['PUT'])
@jwt_required()
def mark_booking_attendance(session_id, kind, booking_id):
    """El estudio marca si el alumno vino (true), faltó (false) o lo deja sin marcar (null). Solo con la clase empezada."""
    admin_user, session, error = _get_session_for_admin(session_id, allow_staff=True)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    attended = data.get('attended')
    if 'attended' not in data or attended not in (True, False, None):
        return build_error_response('Indicá si vino o faltó', 400, 'validation_error')
    if session.starts_at > local_now():
        return build_error_response('La asistencia se marca cuando empieza la clase', 400, 'validation_error')
    model = {'member': ClassBooking, 'public': PublicClassBooking}.get(kind)
    booking = model.query.filter_by(id=booking_id, session_id=session_id).first() if model else None
    if not booking or booking.status != 'confirmed':
        return build_error_response('Turno no encontrado', 404, 'not_found')
    booking.attended = attended
    create_audit_log('class_attendance_marked', 'class_booking', entity_id=booking.id, actor_user_id=admin_user.id,
                     detail=f'session_id={session_id};kind={kind};attended={attended}')
    db.session.commit()
    return jsonify({'success': True, 'attended': booking.attended})


@app.route('/api/v1/admin/class-sessions/<int:session_id>/bookings/<kind>/<int:booking_id>', methods=['DELETE'])
@jwt_required()
def cancel_member_booking(session_id, kind, booking_id):
    """El gimnasio anula un turno y decide si devuelve la clase (?refund=true|false), también con la clase ya dada."""
    admin_user, session, error = _get_session_for_admin(session_id, allow_staff=True)
    if error:
        return error
    refund = request.args.get('refund')
    if refund not in ('true', 'false'):
        return build_error_response('Indicá si se devuelve la clase', 400, 'validation_error')
    model = {'member': ClassBooking, 'public': PublicClassBooking}.get(kind)
    session = lock_for_booking(ClassSession, session_id)
    booking = (model.query.filter_by(id=booking_id, session_id=session_id).populate_existing().first()
               if model and session else None)
    if not booking:
        return build_error_response('Turno no encontrado', 404, 'not_found')

    member = get_booking_member(booking)
    was_confirmed, credit_source = booking.status == 'confirmed', booking.credit_source
    db.session.delete(booking)
    db.session.flush()
    refunded = False
    if was_confirmed and refund == 'true' and member:
        refunded = refund_user_class_credit(member, session.starts_at.date(), credit_source)
    promoted = promote_next_waitlist_for_session(session_id) if was_confirmed else None
    if was_confirmed:
        notify_spot_freed(session, promoted, freed_by=member.id if member else None)
    create_audit_log('class_booking_cancelled_by_gym', 'class_booking', entity_id=booking_id, actor_user_id=admin_user.id,
                     detail=f'session_id={session_id};user_id={member.id if member else None};'
                            f'refund_requested={refund};credit_refunded={refunded}')
    db.session.commit()
    return jsonify({'success': True, 'credit_refunded': refunded, 'waitlist_promoted': bool(promoted)})


@app.route('/api/access/qr', methods=['GET'])
@jwt_required()
def generate_qr():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    
    qr_data = f"GYMIA-USER-{user_id}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    
    access_log = AccessLog(
        user_id=user_id,
        access_type='qr_generated',
        qr_code=qr_data
    )
    
    db.session.add(access_log)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'qr_data': qr_data,
        'user_id': user_id,
        'user_name': user.name if user else None
    })


@app.route('/api/access/logs', methods=['GET'])
@jwt_required()
def get_access_logs():
    user_id = int(get_jwt_identity())
    
    logs = AccessLog.query.filter_by(user_id=user_id).order_by(
        AccessLog.timestamp.desc()
    ).limit(20).all()
    
    return jsonify({
        'logs': [{
            'id': log.id,
            'access_type': log.access_type,
            'qr_code': log.qr_code,
            'timestamp': log.timestamp.isoformat() if log.timestamp else None
        } for log in logs]
    })


@app.route('/api/invoices', methods=['GET'])
@jwt_required()
def get_invoices():
    user_id = int(get_jwt_identity())
    
    invoices = Invoice.query.filter_by(user_id=user_id).order_by(
        Invoice.date.desc()
    ).all()
    
    return jsonify({
        'invoices': [{
            'id': inv.id,
            'invoice_number': inv.invoice_number,
            'date': inv.date.isoformat() if inv.date else None,
            'description': inv.description,
            'amount': inv.amount,
            'status': inv.status,
            'payment_method': inv.payment_method,
            'transaction_id': inv.transaction_id
        } for inv in invoices]
    })


@app.route('/api/invoices/<int:invoice_id>/retry-payment', methods=['POST'])
@jwt_required()
def retry_invoice_payment(invoice_id):
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    invoice = db.session.get(Invoice, invoice_id)
    user = db.session.get(User, invoice.user_id) if invoice and invoice.user_id else None
    if not user or user.gym_settings_id != get_gym_settings_for_user(admin_user).id:
        return build_error_response('Factura no encontrada', 404, 'not_found')

    if invoice.status == 'paid':
        return jsonify({'success': True, 'message': 'La factura ya estaba pagada', 'invoice_id': invoice.id})

    invoice.status = 'paid'
    invoice.payment_method = invoice.payment_method or 'retry_manual'
    invoice.transaction_id = invoice.transaction_id or f'RETRY-{datetime.utcnow().strftime("%Y%m%d%H%M%S")}'

    user.plan_status = 'active'
    if not user.plan_end_date or user.plan_end_date < local_now().date():
        user.plan_end_date = local_now().date() + timedelta(days=30)

    create_audit_log('invoice_payment_retry', 'invoice', invoice.id, actor_user_id=admin_user.id)
    db.session.commit()

    return jsonify({
        'success': True,
        'invoice_id': invoice.id,
        'status': invoice.status,
        'transaction_id': invoice.transaction_id,
    })


@app.route('/api/billing/subscription/freeze', methods=['POST'])
@app.route('/api/billing/subscription/reactivate', methods=['POST'])
@jwt_required()
def subscription_change_by_member():
    # Congelar corre el vencimiento: lo hace el gimnasio desde la ficha (/api/v1/admin/members/<id>/freeze).
    return build_error_response('Pedile al gimnasio que congele o reactive tu abono', 403, 'forbidden')


@app.route('/api/plans', methods=['GET'])
def get_plans():
    return jsonify({
        'plans': [
            {
                'id': 'mensual',
                'name': 'Plan Mensual',
                'price': 5000,
                'interval': 'mes',
                'features': [
                    'Acceso al gimnasio',
                    'Clases grupales básicas',
                    f'App {BRAND_NAME} básica'
                ]
            },
            {
                'id': 'trimestral',
                'name': 'Plan Trimestral',
                'price': 13500,
                'interval': '3 meses',
                'features': [
                    'Acceso al gimnasio',
                    'Todas las clases grupales',
                    f'App {BRAND_NAME} completa',
                    '5% descuento'
                ]
            },
            {
                'id': 'anual',
                'name': 'Plan Anual',
                'price': 45000,
                'interval': 'año',
                'features': [
                    'Acceso ilimitado',
                    'Todas las clases grupales',
                    f'Asistente {ASSISTANT_NAME} con IA',
                    'Seguimiento de progreso',
                    'Soporte 24/7',
                    '15% descuento'
                ],
                'recommended': True
            }
        ]
    })


@app.route('/api/create-preference', methods=['POST'])
@jwt_required()
def create_preference():
    try:
        data = request.json
        user_id = int(get_jwt_identity())

        replay, idempotency_key = replay_idempotent_response('/api/create-preference', user_id)
        if replay:
            return replay

        user = User.query.get(user_id)
        
        plan_id = data.get('plan_id', 'anual')
        plans = {
            'mensual': {'name': 'Plan Mensual', 'price': 5000},
            'trimestral': {'name': 'Plan Trimestral', 'price': 13500},
            'anual': {'name': 'Plan Anual', 'price': 45000}
        }
        
        if plan_id not in plans:
            return jsonify({'error': 'Plan no encontrado'}), 400
        
        plan = plans[plan_id]
        
        preference_data = {
            'items': [{
                'title': f'{BRAND_NAME} - {plan["name"]}',
                'quantity': 1,
                'currency_id': 'ARS',
                'unit_price': float(plan['price'])
            }],
            'payer': {
                'email': user.email if user else data.get('email')
            },
            'back_urls': {
                'success': f"{data.get('success_url', '')}/payment-success.html",
                'failure': f"{data.get('failure_url', '')}/index.html"
            },
            'external_reference': str(user_id),
            'notification_url': data.get('webhook_url', 'http://localhost:5000/api/webhook/mercadopago'),
            'auto_return': 'approved'
        }
        
        result = mp.preference().create(preference_data)
        
        if result['status'] == 201:
            payload = {
                'success': True,
                'preference_id': result['response']['id'],
                'init_point': result['response']['init_point']
            }
            store_idempotent_response(idempotency_key, '/api/create-preference', user_id, payload, 200)
            db.session.commit()
            return jsonify(payload)
        
        return jsonify({'error': 'Error al crear preferencia'}), 500
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/webhook/mercadopago', methods=['POST'])
@jwt_required(optional=True)
def webhook_mercadopago():
    try:
        if request.json:
            payment_id = request.json.get('data', {}).get('id')
            topic = request.args.get('topic') or request.json.get('type')
            
            if topic == 'payment' and payment_id:
                result = mp.payment().get(payment_id)
                
                if result['status'] == 200:
                    payment = result['response']
                    user_id = payment.get('external_reference')
                    status = payment['status']
                    
                    if status == 'approved' and user_id:
                        invoice = Invoice(
                            user_id=int(user_id),
                            invoice_number=f'FAC-{datetime.now().year}-{payment_id[:6]}',
                            date=datetime.now().date(),
                            description=f'Membresía {BRAND_NAME}',
                            amount=payment.get('transaction_amount'),
                            status='paid',
                            payment_method=payment.get('payment_type_id'),
                            transaction_id=str(payment_id)
                        )
                        db.session.add(invoice)
                        
                        user = User.query.get(int(user_id))
                        if user:
                            if user.plan == 'anual':
                                user.plan_end_date = datetime.now().date() + timedelta(days=365)
                            elif user.plan == 'trimestral':
                                user.plan_end_date = datetime.now().date() + timedelta(days=90)
                            else:
                                user.plan_end_date = datetime.now().date() + timedelta(days=30)
                            user.plan_status = 'active'
                        
                        db.session.commit()
        
        return jsonify({'received': True})
        
    except Exception as e:
        print(f'Webhook error: {str(e)}')
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/users', methods=['GET'])
@jwt_required()
def get_all_users():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(admin_user)
    # El equipo (recepción) se administra aparte; recepción solo ve alumnos.
    user_query = User.query.filter(User.gym_settings_id == gym_settings.id, User.role != STAFF_ROLE)
    if admin_user.role == STAFF_ROLE:
        user_query = user_query.filter(User.role == 'cliente')
    limit = staff_branch_id(admin_user, gym_settings)
    if limit:
        user_query = user_query.filter(db.or_(User.branch_id == limit, User.branch_id.is_(None)))

    users = user_query.all()
    refresh_class_credits(users)
    db.session.commit()
    today = local_now().date()
    unlimited = {u.id: user_has_unlimited_classes(u, today) for u in users if u.role == 'cliente'}

    gyms_by_id = {gym.id: gym for gym in GymSettings.query.all()}
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    return jsonify({
        'users': [{
            'id': u.id,
            'name': u.name,
            'last_name': u.last_name,
            'email': u.email,
            'dni': u.dni,
            'phone': u.phone,
            'branch_id': u.branch_id,
            'branch_name': branch_names.get(u.branch_id),
            'app_access_enabled': u.app_access_enabled is not False,
            'plan': u.plan,
            'plan_status': u.plan_status,
            'class_credits': int(u.class_credits or 0),
            'class_credits_total': int(u.class_credits_total or u.class_credits or 0),
            'class_credits_from': u.class_credits_from.isoformat() if u.class_credits_from else None,
            'class_credits_until': u.class_credits_until.isoformat() if u.class_credits_until else None,
            'plan_end_date': u.plan_end_date.isoformat() if u.plan_end_date else None,
            'classes_unlimited': unlimited.get(u.id, False),
            'status': overview_rules.member_status({
                'plan_status': u.plan_status, 'plan_end_date': u.plan_end_date, 'class_credits': u.class_credits,
                'unlimited': unlimited.get(u.id, False)}, today) if u.role == 'cliente' else None,
            'role': u.role,
            'gym_settings_id': u.gym_settings_id,
            'gym_name': gyms_by_id[u.gym_settings_id].gym_name if u.gym_settings_id in gyms_by_id else None,
            'created_at': u.created_at.isoformat() if u.created_at else None
        } for u in users]
    })


@app.route('/api/v1/admin/gyms', methods=['GET'])
@jwt_required()
def list_gyms_for_admin_assignment():
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(user)
    if gym_settings:
        gyms = [gym_settings]
    else:
        gyms = GymSettings.query.order_by(GymSettings.gym_name.asc()).all()

    return jsonify({
        'gyms': [
            {
                'id': gym.id,
                'gym_name': gym.gym_name or 'Mi Gimnasio',
                'gym_subdomain': gym.gym_subdomain,
                'admin_id': gym.admin_id,
            }
            for gym in gyms
        ]
    })


@app.route('/api/v1/admin/users', methods=['POST'])
@jwt_required()
def create_user_as_admin():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden

    data = request.json or {}
    gym_settings = get_gym_settings_for_user(admin_user)
    if data.get('gym_settings_id') not in (None, '') and str(data['gym_settings_id']) != str(gym_settings.id):
        return build_error_response('No podés crear usuarios en otro gimnasio', 403, 'forbidden')

    # Email y contraseña son opcionales: sin ellos el alumno queda cargado pero sin acceso a la app.
    password = data.get('password') or ''
    profile, field_errors = validate_member_update({
        key: data.get(key) for key in ('name', 'last_name', 'email', 'dni', 'phone', 'birth_date')})
    staff_limit = staff_branch_id(admin_user, gym_settings)
    raw_branch = data.get('branch_id')
    if staff_limit and raw_branch in (None, ''):
        raw_branch = staff_limit  # Recepción carga en su sucursal sin tener que elegirla.
    branch_id, branch_error = resolve_branch_id(gym_settings.id, raw_branch)
    if not branch_error and staff_limit and branch_id != staff_limit:
        branch_error = 'Solo podés cargar alumnos en tu sucursal.'
    if branch_error:
        field_errors['branch_id'] = branch_error
    if password and not field_errors.get('email') and not profile.get('email') and not profile.get('dni'):
        field_errors['dni'] = 'Para darle una contraseña hace falta el DNI o el email (es su usuario).'
    password_error = validate_new_password(password) if password else None
    if password_error:
        field_errors['password'] = password_error
    if profile.get('email') and User.query.filter_by(email=profile['email']).first():
        field_errors['email'] = 'El email ya está registrado'
    if profile.get('dni') and User.query.filter_by(gym_settings_id=gym_settings.id, dni=profile['dni']).first():
        field_errors['dni'] = 'Ya hay otro socio con ese DNI en el gimnasio.'
    if field_errors:
        return build_error_response(' '.join(field_errors.values()), 400, 'validation_error')
    name, email = profile['name'], profile['email']

    initials = ''.join([n[0] for n in name.split()])[:2].upper() or 'U'
    user = User(
        **profile,
        # Sin contraseña asignada se guarda una aleatoria que nadie conoce.
        password=bcrypt.generate_password_hash(password or secrets.token_urlsafe(32)).decode('utf-8'),
        avatar_initials=initials,
        role='cliente',
        gym_settings_id=gym_settings.id,
        branch_id=branch_id,
        app_access_enabled=bool(password),
        password_by_staff=bool(password),
        # Todavía sin abono: con None se aplicaría el default 'mensual'.
        plan=null(),
        plan_status='inactive',
    )

    db.session.add(user)
    create_audit_log(
        'admin_user_created',
        'user',
        actor_user_id=admin_user.id,
        detail=f'user_email={email};gym_settings_id={gym_settings.id};branch_id={branch_id}'
    )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return build_error_response('El email o DNI ya está en uso por otro socio', 409, 'conflict')

    return jsonify({
        'success': True,
        'user': {
            'id': user.id,
            'name': user.name,
            'last_name': user.last_name,
            'email': user.email,
            'role': user.role,
            'gym_settings_id': user.gym_settings_id,
            'gym_name': gym_settings.gym_name,
        }
    }), 201


@app.route('/api/v1/admin/users/<int:target_user_id>/class-credits', methods=['PATCH'])
@jwt_required()
def update_user_class_credits_as_admin(target_user_id):
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    target_user = User.query.get(target_user_id)
    if not target_user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    if target_user.role == 'admin':
        return build_error_response('No se puede modificar saldo de clases de un administrador', 400, 'validation_error')

    admin_gym = get_gym_settings_for_user(admin_user)
    if admin_gym and target_user.gym_settings_id != admin_gym.id:
        return build_error_response('No podés modificar clientes de otro gimnasio', 403, 'forbidden')

    data = request.json or {}

    if 'class_credits' in data:
        try:
            credits = int(data.get('class_credits'))
        except (TypeError, ValueError):
            return build_error_response('Cantidad de clases inválida', 400, 'validation_error')
        if credits < 0:
            return build_error_response('La cantidad de clases no puede ser negativa', 400, 'validation_error')
        target_user.class_credits = credits
        if 'class_credits_total' not in data:
            target_user.class_credits_total = credits

    if 'class_credits_total' in data:
        try:
            total = int(data.get('class_credits_total'))
        except (TypeError, ValueError):
            return build_error_response('Total de clases inválido', 400, 'validation_error')
        if total < 0:
            return build_error_response('El total de clases no puede ser negativo', 400, 'validation_error')
        if total < int(target_user.class_credits or 0):
            return build_error_response('El total de clases no puede ser menor a las disponibles', 400, 'validation_error')
        target_user.class_credits_total = total

    if 'class_credits_from' in data:
        parsed_from = parse_iso_date(data.get('class_credits_from'))
        if data.get('class_credits_from') not in (None, '') and not parsed_from:
            return build_error_response('Fecha "desde" inválida', 400, 'validation_error')
        target_user.class_credits_from = parsed_from

    if 'class_credits_until' in data:
        parsed_until = parse_iso_date(data.get('class_credits_until'))
        if data.get('class_credits_until') not in (None, '') and not parsed_until:
            return build_error_response('Fecha "hasta" inválida', 400, 'validation_error')
        target_user.class_credits_until = parsed_until

    if target_user.class_credits_from and target_user.class_credits_until and target_user.class_credits_from > target_user.class_credits_until:
        return build_error_response('La fecha "desde" no puede ser mayor a "hasta"', 400, 'validation_error')

    normalize_user_class_credits(target_user)
    create_audit_log(
        'admin_user_class_credits_updated',
        'user',
        target_user.id,
        actor_user_id=admin_user.id,
        detail=f'class_credits={target_user.class_credits};from={target_user.class_credits_from};until={target_user.class_credits_until}',
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'user': {
            'id': target_user.id,
            'class_credits': int(target_user.class_credits or 0),
            'class_credits_total': int(target_user.class_credits_total or target_user.class_credits or 0),
            'class_credits_from': target_user.class_credits_from.isoformat() if target_user.class_credits_from else None,
            'class_credits_until': target_user.class_credits_until.isoformat() if target_user.class_credits_until else None,
        },
    })


@app.route('/api/v1/admin/users/<int:target_user_id>/class-credits/add', methods=['POST'])
@jwt_required()
def add_user_class_credits_as_admin(target_user_id):
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    target_user = User.query.get(target_user_id)
    if not target_user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    if target_user.role == 'admin':
        return build_error_response('No se puede cargar clases a un administrador', 400, 'validation_error')

    admin_gym = get_gym_settings_for_user(admin_user)
    if admin_gym and target_user.gym_settings_id != admin_gym.id:
        return build_error_response('No podés modificar clientes de otro gimnasio', 403, 'forbidden')

    data = request.json or {}
    try:
        quantity = int(data.get('quantity'))
    except (TypeError, ValueError):
        return build_error_response('Cantidad inválida', 400, 'validation_error')

    if quantity <= 0:
        return build_error_response('La cantidad debe ser mayor a cero', 400, 'validation_error')

    credits_until = parse_iso_date(data.get('class_credits_until'))
    if not credits_until:
        return build_error_response('La fecha de vencimiento es obligatoria', 400, 'validation_error')

    credits_from = parse_iso_date(data.get('class_credits_from')) or local_now().date()
    if credits_from > credits_until:
        return build_error_response('La fecha "desde" no puede ser mayor a "hasta"', 400, 'validation_error')

    normalize_user_class_credits(target_user)
    target_user.class_credits = max(int(target_user.class_credits or 0), 0) + quantity
    target_user.class_credits_total = max(int(target_user.class_credits_total or 0), 0) + quantity
    target_user.class_credits_from = credits_from
    target_user.class_credits_until = credits_until

    create_audit_log(
        'admin_user_class_credits_added',
        'user',
        target_user.id,
        actor_user_id=admin_user.id,
        detail=f'quantity={quantity};class_credits={target_user.class_credits};from={credits_from};until={credits_until}',
    )
    db.session.commit()

    return jsonify({
        'success': True,
        'user': {
            'id': target_user.id,
            'class_credits': int(target_user.class_credits or 0),
            'class_credits_total': int(target_user.class_credits_total or target_user.class_credits or 0),
            'class_credits_from': target_user.class_credits_from.isoformat() if target_user.class_credits_from else None,
            'class_credits_until': target_user.class_credits_until.isoformat() if target_user.class_credits_until else None,
        },
    })


def _read_member_import_upload():
    """Lee el archivo subido. Devuelve ((headers, rows), None) o (None, respuesta_error)."""
    upload = request.files.get('file')
    if not upload or not upload.filename:
        return None, build_error_response('Subí un archivo .xlsx o .csv', 400, 'validation_error')
    try:
        return read_table(upload.filename, upload.read()), None
    except ImportFileError as exc:
        return None, build_error_response(str(exc), 400, 'invalid_import_file')


def _member_import_admin_gym():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return None, None, forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    if not gym_settings:
        return admin_user, None, build_error_response(
            'Configurá tu gimnasio antes de importar socios', 400, 'gym_not_configured')
    return admin_user, gym_settings, None


@app.route('/api/v1/admin/members/import/preview', methods=['POST'])
@jwt_required()
def preview_member_import():
    _admin_user, _gym_settings, forbidden = _member_import_admin_gym()
    if forbidden:
        return forbidden
    table, error = _read_member_import_upload()
    if error:
        return error
    headers, rows = table
    return jsonify({
        'success': True,
        'headers': headers,
        'total_rows': len(rows),
        'sample_rows': [[preview_cell_text(c) for c in row] for row in rows[:5]],
        'fields': fields_spec(),
        'suggested_mapping': suggest_mapping(headers),
    })


@app.route('/api/v1/admin/members/import', methods=['POST'])
@jwt_required()
def import_members():
    """Valida (dry_run=true) o importa socios al gimnasio del admin.

    Socios existentes (mismo DNI en el gimnasio o mismo email) se saltean, así que
    reimportar el mismo archivo no duplica datos.
    """
    admin_user, gym_settings, forbidden = _member_import_admin_gym()
    if forbidden:
        return forbidden
    table, error = _read_member_import_upload()
    if error:
        return error
    headers, rows = table

    try:
        raw_mapping = json.loads(request.form.get('mapping') or '{}')
        if not isinstance(raw_mapping, dict):
            raise ValueError
    except ValueError:
        return build_error_response('Mapeo de columnas inválido', 400, 'validation_error')
    try:
        mapping = validate_mapping(raw_mapping, len(headers))
    except ImportFileError as exc:
        return build_error_response(str(exc), 400, 'validation_error')

    dry_run = (request.form.get('dry_run') or 'true').lower() != 'false'
    members = build_member_rows(rows, mapping)

    dnis = {m.data['dni'] for m in members if m.data.get('dni')}
    emails = {m.data['email'] for m in members if m.data.get('email')}
    existing_dni = set()
    if dnis:
        existing_dni = {
            row.dni for row in User.query.with_entities(User.dni)
            .filter(User.gym_settings_id == gym_settings.id, User.dni.in_(dnis)).all()
        }
    existing_email = {}
    if emails:
        existing_email = {
            row.email: row.gym_settings_id for row in User.query.with_entities(User.email, User.gym_settings_id)
            .filter(User.email.in_(emails)).all()
        }

    # El texto de la columna "abono" se vincula al tipo de abono del gimnasio con ese nombre.
    types_by_name = {
        t.name.lower(): t for t in MembershipType.query.filter_by(gym_settings_id=gym_settings.id).all()
    }

    branches_by_name = {normalize_header(b.name): b for b in active_branches(gym_settings.id)}

    results = []
    to_create = []
    for member in members:
        branch_name = member.data.get('branch')
        if branches_by_name and normalize_header(branch_name) not in branches_by_name:
            member.warnings.append(
                f'La sucursal "{branch_name}" no existe: queda sin sucursal y no podrá reservar.' if branch_name
                else 'Sin sucursal: no podrá reservar hasta que se la asignes.')
        plan_name = (member.data.get('plan') or '').strip()
        if plan_name and types_by_name and plan_name.lower() not in types_by_name:
            member.warnings.append(f'El abono "{plan_name}" no coincide con ningún tipo de abono: se guarda solo como texto.')
        status = 'error' if member.errors else 'create'
        messages = list(member.errors) + list(member.warnings)
        if status == 'create':
            if member.data.get('dni') in existing_dni:
                status = 'existing'
                messages.insert(0, 'Ya existe un socio con este DNI en el gimnasio.')
            elif member.data.get('email') in existing_email:
                if existing_email[member.data['email']] == gym_settings.id:
                    status = 'existing'
                    messages.insert(0, 'Ya existe un socio con este email en el gimnasio.')
                else:
                    status = 'error'
                    messages.insert(0, 'Este email ya está en uso por otra cuenta: cargá el socio sin email o con otro.')
        if status == 'create':
            to_create.append(member)
        results.append({
            'row': member.row_number,
            'name': ' '.join(p for p in (member.data.get('name'), member.data.get('last_name')) if p),
            'dni': member.data.get('dni'),
            'email': member.data.get('email'),
            'status': status,
            'messages': messages,
        })

    summary = {
        'total': len(results),
        'to_create': len(to_create),
        'existing': sum(1 for r in results if r['status'] == 'existing'),
        'errors': sum(1 for r in results if r['status'] == 'error'),
        'warnings': sum(1 for m in members if m.warnings),
    }

    if not dry_run and to_create:
        for member in to_create:
            data = member.data
            membership_type = types_by_name.get((data.get('plan') or '').strip().lower())
            branch = branches_by_name.get(normalize_header(data.get('branch')))
            initials = (data['name'][:1] + (data.get('last_name') or data['name'][1:2])[:1]).upper() or 'U'
            db.session.add(User(
                email=data.get('email'),
                # Contraseña aleatoria no comunicada: el socio no puede entrar hasta que se le asigne una.
                password=bcrypt.generate_password_hash(secrets.token_urlsafe(32)).decode('utf-8'),
                name=data['name'],
                last_name=data.get('last_name'),
                avatar_initials=initials,
                role='cliente',
                gym_settings_id=gym_settings.id,
                dni=data.get('dni'),
                phone=data.get('phone'),
                birth_date=data.get('birth_date'),
                medical_certificate_until=data.get('medical_certificate_until'),
                notes=data.get('notes'),
                # null() explícito: con None SQLAlchemy aplicaría el default 'mensual' e inventaría un abono.
                plan=(membership_type.name if membership_type else data.get('plan')) or null(),
                membership_type_id=membership_type.id if membership_type else None,
                plan_end_date=data.get('plan_end_date'),
                plan_status=data['plan_status'],
                membership_start=data.get('membership_start'),
                app_access_enabled=False,
                branch_id=branch.id if branch else None,
                **_imported_class_credits(membership_type, data),
            ))
        create_audit_log(
            'members_imported',
            'gym_settings',
            entity_id=gym_settings.id,
            actor_user_id=admin_user.id,
            detail=(f'created={summary["to_create"]};existing={summary["existing"]};'
                    f'errors={summary["errors"]};total={summary["total"]}'),
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return build_error_response(
                'Otro proceso cargó socios con el mismo DNI o email mientras importabas. Volvé a validar el archivo.',
                409, 'import_conflict')

    return jsonify({
        'success': True,
        'dry_run': dry_run,
        'imported': 0 if dry_run else summary['to_create'],
        'summary': summary,
        'rows': results,
    })


def _imported_class_credits(membership_type, data):
    """Créditos para un socio importado con abono por cantidad de clases y período vigente.

    No sabemos cuántas usó en el sistema anterior: se le cargan las del período completo.
    """
    end = data.get('plan_end_date')
    today = local_now().date()
    if not membership_type or membership_type.class_credits is None or not end or end < today:
        return {}
    start = data.get('membership_start')
    if not start or start > end:
        start = today
    return {
        'class_credits': membership_type.class_credits,
        'class_credits_total': membership_type.class_credits,
        'class_credits_from': start,
        'class_credits_until': end,
    }


def _get_member_for_admin(member_id):
    """Devuelve (admin, socio, None) o (None, None, respuesta_error). El socio debe ser del gimnasio del admin
    (y de su sucursal, para recepción limitada a una). Recepción puede todo lo de la ficha."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return None, None, forbidden
    admin_gym = get_gym_settings_for_user(admin_user)
    if not admin_gym:
        return None, None, build_error_response('Configurá tu gimnasio primero', 400, 'gym_not_configured')
    member = User.query.get(member_id)
    # 404 también para socios de otro gimnasio: no revelar que existen.
    if (not member or member.role != 'cliente' or member.gym_settings_id != admin_gym.id
            or not staff_sees_branch(admin_user, admin_gym, member.branch_id)):
        return None, None, build_error_response('Socio no encontrado', 404, 'not_found')
    return admin_user, member, None


def _serialize_member_profile(member):
    def iso(value):
        return value.isoformat() if value else None

    membership_type = db.session.get(MembershipType, member.membership_type_id) if member.membership_type_id else None
    pending = upcoming_contracts(member)
    current = MembershipContract.query.filter_by(user_id=member.id, status='current').order_by(MembershipContract.id.desc()).first()
    paid = contracts_paid([c.id for c in pending] + ([current.id] if current else []))
    payments = Payment.query.filter_by(user_id=member.id).order_by(Payment.paid_on.desc(), Payment.id.desc()).limit(30).all()
    names = payment_names(payments)

    return {
        'id': member.id,
        'name': member.name,
        'last_name': member.last_name,
        'email': member.email,
        'dni': member.dni,
        'phone': member.phone,
        'branch_id': member.branch_id,
        'birth_date': iso(member.birth_date),
        'age': age_on(member.birth_date),
        'medical_certificate_until': iso(member.medical_certificate_until),
        'medical_certificate_status': medical_certificate_status(member.medical_certificate_until),
        'notes': member.notes,
        'plan': member.plan,
        'plan_status': member.plan_status,
        'plan_end_date': iso(member.plan_end_date),
        'membership_start': iso(member.membership_start),
        'class_credits': int(member.class_credits or 0),
        'class_credits_total': int(member.class_credits_total or 0),
        'class_credits_until': iso(member.class_credits_until),
        'classes_unlimited': user_has_unlimited_classes(member),
        'membership_type': _serialize_membership_type(membership_type) if membership_type else None,
        'class_credits_from': iso(member.class_credits_from),
        'upcoming_contracts': [{
            'id': c.id,
            'name': c.name,
            'starts_on': iso(c.starts_on),
            'ends_on': iso(c.ends_on),
            'credits_total': c.credits_total,
            'credits_left': c.credits_left,
            **contract_money(c, paid),
        } for c in pending],
        'current_contract': {'id': current.id, 'name': current.name, 'starts_on': iso(current.starts_on),
                             'ends_on': iso(current.ends_on), **contract_money(current, paid)} if current else None,
        'payments': [serialize_payment(p, names) for p in payments],
        'suggested_start_date': renewal_start(
            pending[-1].ends_on if pending else member.plan_end_date, local_now().date()).isoformat(),
        'app_access_enabled': member.app_access_enabled is not False,
        'created_at': iso(member.created_at),
    }


@app.route('/api/v1/admin/members/<int:member_id>', methods=['GET'])
@jwt_required()
def get_member_profile(member_id):
    _admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    normalize_user_class_credits(member)
    db.session.commit()
    return jsonify({'success': True, 'member': _serialize_member_profile(member)})


@app.route('/api/v1/admin/members/<int:member_id>', methods=['PATCH'])
@jwt_required()
def update_member_profile(member_id):
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return build_error_response('No hay cambios para guardar', 400, 'validation_error')

    branch_given = 'branch_id' in data
    branch_raw = data.pop('branch_id', None)
    changes, field_errors = validate_member_update(data)
    if branch_given:
        changes['branch_id'], branch_error = resolve_branch_id(member.gym_settings_id, branch_raw)
        if not branch_error and changes['branch_id'] != member.branch_id and staff_branch_id(
                admin_user, get_gym_settings_for_user(admin_user)) not in (None, changes['branch_id']):
            branch_error = 'Solo podés asignar alumnos a tu sucursal.'
        if branch_error:
            field_errors['branch_id'] = branch_error
    if not field_errors and changes.get('email') and changes['email'] != member.email:
        if User.query.filter(User.email == changes['email'], User.id != member.id).first():
            field_errors['email'] = 'Ese email ya está registrado.'
    if not field_errors and changes.get('dni') and changes['dni'] != member.dni:
        if User.query.filter(User.gym_settings_id == member.gym_settings_id,
                             User.dni == changes['dni'], User.id != member.id).first():
            field_errors['dni'] = 'Ya hay otro socio con ese DNI en el gimnasio.'
    if field_errors:
        payload = {
            'success': False,
            'error': 'Revisá los datos marcados',
            'code': 'validation_error',
            'fields': field_errors,
            'correlation_id': getattr(g, 'correlation_id', None),
        }
        return jsonify(payload), 400

    changed_fields = []
    old_email = member.email
    for key, value in changes.items():
        if getattr(member, key) != value:
            if key == 'plan_end_date':
                move_plan_end(member, value)
            else:
                setattr(member, key, value)
            changed_fields.append(key)
    if 'plan_end_date' in changed_fields:
        member.plan_status = plan_status_for(member.plan_end_date, member.plan_status)
    if 'email' in changed_fields and old_email:
        relink_public_bookings(member, old_email)
    if ('email' in changed_fields or 'dni' in changed_fields) and not member.email and not member.dni:
        # Sin email ni DNI no hay usuario para iniciar sesión.
        member.app_access_enabled = False

    if changed_fields:
        # Solo nombres de campos: los valores (p. ej. notas médicas) no van al log de auditoría.
        create_audit_log('member_profile_updated', 'user', entity_id=member.id, actor_user_id=admin_user.id,
                         detail='fields=' + ','.join(sorted(changed_fields)))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return build_error_response('El email o DNI ya está en uso por otro socio', 409, 'conflict')

    return jsonify({'success': True, 'changed_fields': changed_fields, 'member': _serialize_member_profile(member)})


@app.route('/api/v1/admin/members/<int:member_id>/password', methods=['POST'])
@jwt_required()
def set_member_password(member_id):
    """El admin asigna una contraseña y habilita el acceso del socio a la app."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    if not member.email and not member.dni:
        return build_error_response('Cargá el DNI o el email en la ficha: es el usuario para iniciar sesión',
                                    400, 'email_required')
    data = request.get_json(silent=True) or {}
    password_error = validate_new_password(data.get('password'))
    if password_error:
        return build_error_response(password_error, 400, 'validation_error')

    member.password = bcrypt.generate_password_hash(data['password']).decode('utf-8')
    member.password_by_staff = True
    member.app_access_enabled = True
    revoke_sessions(member)
    create_audit_log('member_password_set_by_admin', 'user', entity_id=member.id, actor_user_id=admin_user.id)
    db.session.commit()
    return jsonify({'success': True, 'member': _serialize_member_profile(member)})


def _serialize_membership_type(membership_type, members_count=None):
    payload = {
        'id': membership_type.id,
        'name': membership_type.name,
        'description': membership_type.description,
        'price': float(membership_type.price or 0),
        'duration_unit': membership_type.duration_unit,
        'duration_count': membership_type.duration_count,
        'class_credits': membership_type.class_credits,
        'is_active': bool(membership_type.is_active),
    }
    if members_count is not None:
        payload['members_count'] = members_count
    return payload


def _membership_type_validation_error(field_errors):
    return jsonify({
        'success': False,
        'error': 'Revisá los datos marcados',
        'code': 'validation_error',
        'fields': field_errors,
        'correlation_id': getattr(g, 'correlation_id', None),
    }), 400


def _membership_type_name_taken(gym_settings_id, name, exclude_id=None):
    query = MembershipType.query.filter(
        MembershipType.gym_settings_id == gym_settings_id,
        db.func.lower(MembershipType.name) == name.lower(),
    )
    if exclude_id:
        query = query.filter(MembershipType.id != exclude_id)
    return query.first() is not None


def _get_membership_type_for_admin(type_id):
    """Devuelve (admin, gym, tipo, None) o (None, None, None, error). 404 si es de otro gimnasio."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return None, None, None, forbidden
    gym = get_gym_settings_for_user(admin_user)
    membership_type = db.session.get(MembershipType, type_id)
    if not membership_type or membership_type.gym_settings_id != gym.id:
        return None, None, None, build_error_response('Tipo de abono no encontrado', 404, 'not_found')
    return admin_user, gym, membership_type, None


@app.route('/api/v1/admin/membership-types', methods=['GET'])
@jwt_required()
def list_membership_types():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    counts = dict(
        db.session.query(User.membership_type_id, db.func.count(User.id))
        .filter(User.gym_settings_id == gym.id, User.membership_type_id.isnot(None))
        .group_by(User.membership_type_id).all()
    )
    types = (MembershipType.query.filter_by(gym_settings_id=gym.id)
             .order_by(MembershipType.is_active.desc(), MembershipType.name.asc()).all())
    return jsonify({
        'success': True,
        'membership_types': [_serialize_membership_type(t, counts.get(t.id, 0)) for t in types],
    })


@app.route('/api/v1/admin/membership-types', methods=['POST'])
@jwt_required()
def create_membership_type():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    endpoint = '/api/v1/admin/membership-types'
    replay, idempotency_key = replay_idempotent_response(endpoint, admin_user.id)
    if replay:
        return replay
    gym = get_gym_settings_for_user(admin_user)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return build_error_response('Datos inválidos', 400, 'validation_error')
    values, field_errors = validate_membership_type(data)
    if not field_errors and _membership_type_name_taken(gym.id, values['name']):
        field_errors['name'] = 'Ya existe un abono con ese nombre.'
    if field_errors:
        return _membership_type_validation_error(field_errors)

    membership_type = MembershipType(gym_settings_id=gym.id, **values)
    db.session.add(membership_type)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return _membership_type_validation_error({'name': 'Ya existe un abono con ese nombre.'})
    create_audit_log('membership_type_created', 'membership_type', entity_id=membership_type.id,
                     actor_user_id=admin_user.id, detail=f'name={membership_type.name}')
    payload = {'success': True, 'membership_type': _serialize_membership_type(membership_type, 0)}
    store_idempotent_response(idempotency_key, endpoint, admin_user.id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/v1/admin/membership-types/<int:type_id>', methods=['PATCH'])
@jwt_required()
def update_membership_type(type_id):
    admin_user, gym, membership_type, error = _get_membership_type_for_admin(type_id)
    if error:
        return error
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return build_error_response('No hay cambios para guardar', 400, 'validation_error')

    values, field_errors = validate_membership_type(data, partial=True)
    if not field_errors and ('duration_unit' in values or 'duration_count' in values):
        duration_error = validate_duration_limit(
            values.get('duration_unit', membership_type.duration_unit),
            values.get('duration_count', membership_type.duration_count),
        )
        if duration_error:
            field_errors['duration_count'] = duration_error
    if not field_errors and 'name' in values and _membership_type_name_taken(gym.id, values['name'], membership_type.id):
        field_errors['name'] = 'Ya existe un abono con ese nombre.'
    if field_errors:
        return _membership_type_validation_error(field_errors)

    changed_fields = [key for key, value in values.items() if getattr(membership_type, key) != value]
    for key in changed_fields:
        setattr(membership_type, key, values[key])
    if 'name' in changed_fields:
        # Los socios con este abono muestran el nombre nuevo.
        User.query.filter_by(membership_type_id=membership_type.id).update(
            {User.plan: membership_type.name}, synchronize_session=False)

    if changed_fields:
        # Los cambios de precio, duración o clases rigen para las próximas asignaciones;
        # los períodos ya asignados conservan sus fechas y créditos.
        create_audit_log('membership_type_updated', 'membership_type', entity_id=membership_type.id,
                         actor_user_id=admin_user.id, detail='fields=' + ','.join(sorted(changed_fields)))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return _membership_type_validation_error({'name': 'Ya existe un abono con ese nombre.'})

    members_count = User.query.filter_by(membership_type_id=membership_type.id).count()
    return jsonify({
        'success': True,
        'changed_fields': changed_fields,
        'membership_type': _serialize_membership_type(membership_type, members_count),
    })


@app.route('/api/v1/admin/membership-types/<int:type_id>', methods=['DELETE'])
@jwt_required()
def delete_membership_type(type_id):
    admin_user, _gym, membership_type, error = _get_membership_type_for_admin(type_id)
    if error:
        return error
    members_count = User.query.filter_by(membership_type_id=membership_type.id).count()
    if members_count:
        return build_error_response(
            f'Hay {members_count} socio(s) con este abono: desactivalo en vez de eliminarlo', 409, 'conflict')
    if MembershipContract.query.filter_by(membership_type_id=membership_type.id).first():
        return build_error_response(
            'Hay contratos registrados con este abono: desactivalo en vez de eliminarlo', 409, 'conflict')
    create_audit_log('membership_type_deleted', 'membership_type', entity_id=membership_type.id,
                     actor_user_id=admin_user.id, detail=f'name={membership_type.name}')
    db.session.delete(membership_type)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/v1/admin/members/<int:member_id>/membership', methods=['POST'])
@jwt_required()
def assign_member_membership(member_id):
    """Asigna o renueva el abono de un socio: fija período, estado y créditos de clase."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    endpoint = f'/api/v1/admin/members/{member_id}/membership'
    replay, idempotency_key = replay_idempotent_response(endpoint, admin_user.id)
    if replay:
        return replay

    data = request.get_json(silent=True) or {}
    try:
        type_id = int(data.get('membership_type_id'))
    except (TypeError, ValueError):
        return build_error_response('Elegí un tipo de abono', 400, 'validation_error')
    membership_type = db.session.get(MembershipType, type_id)
    if not membership_type or membership_type.gym_settings_id != member.gym_settings_id:
        return build_error_response('Tipo de abono no encontrado', 404, 'not_found')
    if not membership_type.is_active:
        return build_error_response('Ese abono está desactivado', 400, 'validation_error')

    today = local_now().date()
    start, start_error = parse_start_date(data.get('start_date'), today)
    if start_error:
        return build_error_response(start_error, 400, 'validation_error')
    payment_data = data.get('payment')
    if payment_data is not None:
        if not isinstance(payment_data, dict):
            return build_error_response('Datos del cobro inválidos', 400, 'validation_error')
        payment_values, payment_errors = validate_payment({**payment_data, 'kind': 'payment'}, today)
        if payment_errors:
            return payment_fields_error(payment_errors)
    end = period_end(start, membership_type.duration_unit, membership_type.duration_count)

    member = lock_for_booking(User, member.id)
    normalize_user_class_credits(member)
    pending = upcoming_contracts(member)
    if any(start <= c.ends_on and end >= c.starts_on for c in pending):
        return build_error_response(
            f'Ya hay una renovación del {pending[0].starts_on.strftime("%d/%m/%Y")} al '
            f'{pending[-1].ends_on.strftime("%d/%m/%Y")}: empezá después o anulala primero', 409, 'conflict')

    contract = MembershipContract(
        user_id=member.id,
        membership_type_id=membership_type.id,
        name=membership_type.name,
        price=membership_type.price,
        starts_on=start,
        ends_on=end,
        credits_total=membership_type.class_credits,
        credits_left=membership_type.class_credits,
        status='upcoming',
        created_by=admin_user.id,
    )
    db.session.add(contract)
    db.session.flush()
    plan_in_force = bool(member.plan_end_date and member.plan_end_date >= today)
    if start > today and not (plan_in_force and start <= member.plan_end_date):
        pass  # Empieza más adelante: queda en espera y no toca lo que el socio tiene hoy.
    else:
        # Dentro del período vigente lo reemplaza; si no había abono vigente, empieza uno nuevo.
        start_contract(member, contract, closing_status='replaced' if plan_in_force else 'finished')
    if not member.membership_start:
        member.membership_start = start
    if payment_data is not None:
        gym_settings = db.session.get(GymSettings, member.gym_settings_id)
        _payment, payment_error = add_payment(admin_user, gym_settings, payment_values, member, contract,
                                              payment_data.get('branch_id'))
        if payment_error:
            db.session.rollback()
            return payment_error

    create_audit_log('member_membership_assigned', 'user', entity_id=member.id, actor_user_id=admin_user.id,
                     detail=f'contract_id={contract.id};status={contract.status};membership_type_id={membership_type.id};start={start.isoformat()};end={end.isoformat()}')
    payload = {'success': True, 'member': _serialize_member_profile(member)}
    store_idempotent_response(idempotency_key, endpoint, admin_user.id, payload, 200)
    db.session.commit()
    return jsonify(payload)


@app.route('/api/v1/admin/members/<int:member_id>/contracts/<int:contract_id>', methods=['DELETE'])
@jwt_required()
def cancel_upcoming_contract(member_id, contract_id):
    """Anula una renovación que todavía no empezó."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    member = lock_for_booking(User, member.id)
    normalize_user_class_credits(member)
    contract = MembershipContract.query.filter_by(id=contract_id, user_id=member.id, status='upcoming').first()
    if not contract:
        return build_error_response('Renovación no encontrada', 404, 'not_found')
    if Payment.query.filter_by(contract_id=contract.id, voided_at=None).first():
        return build_error_response('La renovación tiene cobros: anulalos primero desde la ficha', 409, 'conflict')
    for model, owner in ((ClassBooking, ClassBooking.user_id == member.id),
                         (PublicClassBooking, PublicClassBooking.client_email == member.email)):
        # Las reservas de un abono libre no guardan el contrato: se buscan por fecha.
        booked = (db.session.query(model.id).join(ClassSession, model.session_id == ClassSession.id)
                  .filter(owner, model.status == 'confirmed',
                          db.or_(model.credit_source == f'contract:{contract.id}',
                                 db.and_(ClassSession.starts_at >= datetime.combine(contract.starts_on, datetime.min.time()),
                                         ClassSession.starts_at < datetime.combine(contract.ends_on + timedelta(days=1), datetime.min.time())))))
        if booked.first():
            return build_error_response(
                'El socio ya reservó clases de esa renovación: hay que cancelarlas primero', 409, 'conflict')
    contract.status = 'cancelled'
    create_audit_log('member_renewal_cancelled', 'membership_contract', entity_id=contract.id,
                     actor_user_id=admin_user.id, detail=f'user_id={member.id}')
    db.session.commit()
    return jsonify({'success': True, 'member': _serialize_member_profile(member)})


# --- Cobros y caja (endpoints) ---

@app.route('/api/v1/admin/payments', methods=['POST'])
@jwt_required()
def create_payment():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    endpoint = '/api/v1/admin/payments'
    replay, idempotency_key = replay_idempotent_response(endpoint, admin_user.id)
    if replay:
        return replay
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return build_error_response('Datos inválidos', 400, 'validation_error')
    values, errors = validate_payment(data, local_now().date())
    if errors:
        return payment_fields_error(errors)

    member = contract = None
    if values['kind'] == 'payment':
        member_id = data.get('member_id')
        if not isinstance(member_id, int) or isinstance(member_id, bool):
            return build_error_response('Elegí el alumno que paga', 400, 'validation_error')
        _admin, member, error = _get_member_for_admin(member_id)
        if error:
            return error
        if data.get('contract_id') not in (None, ''):
            contract = MembershipContract.query.filter_by(id=data.get('contract_id'), user_id=member.id).first()
            if not contract or contract.status == 'cancelled':
                return build_error_response('Abono no encontrado', 404, 'not_found')
        elif not values['description']:
            return payment_fields_error({'description': 'Si no es un abono, contá qué paga (p. ej. matrícula).'})

    payment, error = add_payment(admin_user, gym_settings, values, member, contract, data.get('branch_id'))
    if error:
        return error
    payload = {'success': True, 'payment': serialize_payment(payment, payment_names([payment]))}
    store_idempotent_response(idempotency_key, endpoint, admin_user.id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/v1/admin/payments/<int:payment_id>/void', methods=['POST'])
@jwt_required()
def void_payment(payment_id):
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    reason = validate_void_reason((request.get_json(silent=True) or {}).get('reason'))
    if not reason:
        return build_error_response('Contá por qué se anula', 400, 'validation_error')
    lock_for_booking(GymSettings, gym_settings.id)
    payment = Payment.query.filter_by(id=payment_id, gym_settings_id=gym_settings.id).populate_existing().first()
    if not payment:
        return build_error_response('Movimiento no encontrado', 404, 'not_found')
    if admin_user.role == STAFF_ROLE and not (
            payment.created_by == admin_user.id and payment.paid_on == local_now().date()
            and staff_sees_branch(admin_user, gym_settings, payment.branch_id)):
        return build_error_response('Recepción solo anula movimientos propios del día: pedíselo al administrador',
                                    403, 'forbidden')
    if payment.voided_at:
        return build_error_response('Ese movimiento ya estaba anulado', 409, 'conflict')
    if find_cash_closure(gym_settings, payment.paid_on, payment.branch_id):
        return build_error_response(
            'La caja de ese día ya está cerrada: registrá un movimiento que lo compense', 409, 'cash_closed')
    payment.voided_at = datetime.utcnow()
    payment.voided_by = admin_user.id
    payment.void_reason = reason
    create_audit_log('payment_voided', 'payment', entity_id=payment.id, actor_user_id=admin_user.id,
                     detail=f'amount={payment.amount};reason={reason}')
    db.session.commit()
    return jsonify({'success': True, 'payment': serialize_payment(payment, payment_names([payment]))})


def _cash_request_scope(gym_settings, raw_day, raw_branch, user=None):
    """(día, sucursal, error) de la caja pedida. Recepción limitada ve solo la caja de su sucursal."""
    limit = staff_branch_id(user, gym_settings)
    if limit and cash_scope(gym_settings, limit):
        raw_branch = limit
    today = local_now().date()
    day = parse_iso_date(raw_day) if raw_day else today
    if not day or day > today:
        return None, None, build_error_response('Fecha inválida', 400, 'validation_error')
    branch_id = None
    if raw_branch not in (None, ''):
        branch_id, branch_error = resolve_branch_id(gym_settings.id, raw_branch)
        if branch_error:
            return None, None, build_error_response(branch_error, 400, 'validation_error')
    return day, branch_id, None


def _day_movements(gym_settings, day, branch_id):
    query = Payment.query.filter_by(gym_settings_id=gym_settings.id, paid_on=day)
    if branch_id:
        query = query.filter(Payment.branch_id == branch_id)
    return query.order_by(Payment.recorded_at, Payment.id).all()


def _summary_payload(movements):
    summary = cash_summary({'kind': p.kind, 'method': p.method, 'amount': p.amount, 'voided': p.voided_at is not None}
                           for p in movements)
    return {
        'by_method': {m: {k: money(v) for k, v in bucket.items()} for m, bucket in summary['by_method'].items()},
        'total_in': money(summary['total_in']),
        'total_out': money(summary['total_out']),
        'total_net': money(summary['total_net']),
        'cash_expected': money(summary['cash_expected']),
        'count': summary['count'],
    }, summary['cash_expected']


@app.route('/api/v1/admin/cash', methods=['GET'])
@jwt_required()
def get_cash_day():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    day, branch_id, error = _cash_request_scope(gym_settings, request.args.get('date'), request.args.get('branch_id'),
                                                admin_user)
    if error:
        return error
    per_branch = bool(gym_settings.cash_per_branch and active_branches(gym_settings.id))
    movements = _day_movements(gym_settings, day, branch_id if per_branch else None)
    summary, _expected = _summary_payload(movements)
    names = payment_names(movements)
    # Con cajas separadas, sin elegir sucursal se ve el total del gimnasio pero no se puede cerrar.
    closable = not per_branch or bool(branch_id)
    closure = find_cash_closure(gym_settings, day, branch_id) if closable else None
    closures = CashClosure.query.filter_by(gym_settings_id=gym_settings.id, day=day).all() if not closable else []
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}

    def closure_payload(item):
        return {
            'branch_id': item.branch_id,
            'branch_name': branch_names.get(item.branch_id),
            'expected_cash': money(item.expected_cash),
            'counted_cash': money(item.counted_cash),
            'difference': money(item.counted_cash - item.expected_cash),
            'note': item.note,
            'closed_at': item.closed_at.isoformat(),
            'closed_by_name': (lambda u: f"{u.name} {u.last_name or ''}".strip() if u else None)(db.session.get(User, item.closed_by)),
        }

    return jsonify({
        'date': day.isoformat(),
        'today': local_now().date().isoformat(),
        'cash_per_branch': per_branch,
        'branch_id': branch_id if per_branch else None,
        # Recepción limitada a una sucursal no elige caja.
        'branch_locked': bool(per_branch and staff_branch_id(admin_user, gym_settings)),
        'movements': [serialize_payment(p, names) for p in movements],
        'summary': summary,
        'closable': closable,
        'closure': closure_payload(closure) if closure else None,
        'closures': [closure_payload(item) for item in closures],
    })


@app.route('/api/v1/admin/cash/close', methods=['POST'])
@jwt_required()
def close_cash_day():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    data = request.get_json(silent=True) or {}
    day, branch_id, error = _cash_request_scope(gym_settings, data.get('date'), data.get('branch_id'), admin_user)
    if error:
        return error
    if gym_settings.cash_per_branch and active_branches(gym_settings.id) and not branch_id:
        return build_error_response('Elegí la sucursal de la caja a cerrar', 400, 'validation_error')
    try:
        counted = parse_money(data.get('counted_cash'))
        if counted < 0 or counted != counted.quantize(Decimal('0.01')):
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError):
        return build_error_response('Cargá el efectivo contado en la caja', 400, 'validation_error')
    note = ' '.join(str(data.get('note') or '').split())[:300] or None

    lock_for_booking(GymSettings, gym_settings.id)
    if find_cash_closure(gym_settings, day, branch_id):
        return build_error_response('Esa caja ya está cerrada', 409, 'cash_closed')
    scope = cash_scope(gym_settings, branch_id)
    summary, expected = _summary_payload(_day_movements(gym_settings, day, scope))
    closure = CashClosure(
        gym_settings_id=gym_settings.id, branch_id=scope, day=day, expected_cash=expected,
        counted_cash=counted.quantize(Decimal('0.01')), summary=json.dumps(summary), note=note,
        closed_by=admin_user.id, closed_at=datetime.utcnow(),
    )
    db.session.add(closure)
    db.session.flush()
    create_audit_log('cash_closed', 'cash_closure', entity_id=closure.id, actor_user_id=admin_user.id,
                     detail=f'day={day};branch_id={scope};expected={expected};counted={closure.counted_cash}')
    db.session.commit()
    return jsonify({'success': True, 'difference': money(closure.counted_cash - closure.expected_cash)}), 201


@app.route('/api/v1/admin/members/expiring', methods=['GET'])
@jwt_required()
def list_expiring_members():
    """Abonos que vencen en los próximos días y todavía no tienen renovación, para avisar por WhatsApp."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    days = request.args.get('days', 3, type=int)
    if days is None or not 0 <= days <= 31:
        return build_error_response('Días inválidos (0 a 31)', 400, 'validation_error')
    today = local_now().date()
    renewed = db.session.query(MembershipContract.user_id).filter(MembershipContract.status == 'upcoming')
    members = User.query.filter(
        User.gym_settings_id == gym_settings.id,
        User.role == 'cliente',
        User.plan_end_date >= today,
        User.plan_end_date <= today + timedelta(days=days),
        ~User.id.in_(renewed),
    ).order_by(User.plan_end_date, User.name).all()
    members = [m for m in members if staff_sees_branch(admin_user, gym_settings, m.branch_id)]
    current = {c.user_id: c for c in MembershipContract.query.filter(
        MembershipContract.user_id.in_([m.id for m in members]), MembershipContract.status == 'current')}
    paid = contracts_paid([c.id for c in current.values()])
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    reminders = {(r.user_id, r.reference_date): r for r in WhatsAppNotification.query.filter(
        WhatsAppNotification.user_id.in_([m.id for m in members]), WhatsAppNotification.kind == KIND_EXPIRY)} if members else {}
    wa_config = _whatsapp_config_for(gym_settings)

    def reminder_payload(member):
        row = reminders.get((member.id, member.plan_end_date))
        return {'status': row.status, 'error': row.error,
                'sent_at': row.sent_at.isoformat() if row.sent_at else None} if row else None

    return jsonify({
        'today': today.isoformat(),
        'gym_name': gym_settings.gym_name,
        'auto_whatsapp': bool(wa_config and wa_config.enabled),
        'members': [{
            'id': m.id,
            'name': m.name,
            'last_name': m.last_name,
            'phone': m.phone,
            'whatsapp': whatsapp_number(m.phone),
            'plan': current[m.id].name if m.id in current else m.plan,
            'plan_end_date': m.plan_end_date.isoformat(),
            'days_left': (m.plan_end_date - today).days,
            'plan_status': m.plan_status,
            'balance': contract_money(current[m.id], paid)['balance'] if m.id in current else 0,
            'branch_id': m.branch_id,
            'branch_name': branch_names.get(m.branch_id),
            'reminder': reminder_payload(m),
        } for m in members],
    })


@app.route('/api/v1/admin/drifting-members', methods=['GET'])
@jwt_required()
def list_drifting_members():
    """Alumnas que se están alejando, con el motivo y un mensaje de WhatsApp listo para mandar."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    result = collect_drifting(admin_user, gym_settings, local_now())
    result['channels'] = [{'key': k, 'label': v} for k, v in FOLLOWUP_CHANNELS.items()]
    return jsonify(result)


@app.route('/api/v1/admin/birthdays', methods=['GET'])
@jwt_required()
def list_birthdays():
    """Cumpleaños de hoy, de esta semana y de las próximas, con el saludo listo para WhatsApp."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    result = collect_birthdays(admin_user, gym_settings, local_now().date())
    result.pop('people')
    return jsonify(result)


@app.route('/api/v1/admin/members/<int:member_id>/followups', methods=['POST'])
@jwt_required()
def create_member_followup(member_id):
    """Anota que el estudio contactó a la alumna (así no le escriben dos veces)."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    channel = str(data.get('channel') or 'whatsapp').strip()
    kind = str(data.get('kind') or 'drift').strip()
    if kind not in FOLLOWUP_KINDS:
        return build_error_response('Tipo de contacto inválido', 400, 'validation_error')
    if channel not in FOLLOWUP_CHANNELS:
        return build_error_response('Elegí cómo la contactaste', 400, 'validation_error')
    note = ' '.join(str(data.get('note') or '').split())
    if len(note) > 300:
        return build_error_response('La nota puede tener hasta 300 letras', 400, 'validation_error')
    row = MemberFollowup(gym_settings_id=member.gym_settings_id, user_id=member.id, kind=kind,
                         channel=channel, note=note or None, created_by=admin_user.id)
    db.session.add(row)
    db.session.flush()
    create_audit_log('member_followup_created', 'member_followup', row.id, admin_user.id,
                     json.dumps({'member_id': member.id, 'channel': channel, 'kind': kind}))
    db.session.commit()
    return jsonify({'success': True, 'id': row.id, 'created_at': row.created_at.isoformat() + 'Z'}), 201


@app.route('/api/v1/admin/members/<int:member_id>/followups/<int:followup_id>', methods=['DELETE'])
@jwt_required()
def delete_member_followup(member_id, followup_id):
    """Deshace un contacto anotado por error."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    row = MemberFollowup.query.filter_by(id=followup_id, user_id=member.id, gym_settings_id=member.gym_settings_id).first()
    if not row:
        return build_error_response('Contacto no encontrado', 404, 'not_found')
    db.session.delete(row)
    create_audit_log('member_followup_deleted', 'member_followup', followup_id, admin_user.id,
                     json.dumps({'member_id': member.id}))
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/v1/admin/members/<int:member_id>/freeze', methods=['POST'])
@jwt_required()
def freeze_member_plan(member_id):
    """Congela el abono y corre el vencimiento (y las renovaciones) esa cantidad de días."""
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    days = data.get('days')
    if isinstance(days, bool) or not isinstance(days, int) or days <= 0 or days > 90:
        return build_error_response('Los días deben ser un número entre 1 y 90', 400, 'validation_error')
    member = lock_for_booking(User, member.id)
    normalize_user_class_credits(member)
    if member.plan_status == 'frozen':
        return build_error_response('El abono ya está congelado', 400, 'validation_error')
    if not member.plan_end_date or member.plan_end_date < local_now().date():
        return build_error_response('El socio no tiene un abono vigente para congelar', 400, 'validation_error')

    pending = upcoming_contracts(member)
    for item in pending:
        item.starts_on += timedelta(days=days)
        item.ends_on += timedelta(days=days)
    db.session.flush()
    move_plan_end(member, member.plan_end_date + timedelta(days=days))
    member.plan_status = 'frozen'
    create_audit_log('subscription_frozen', 'user', entity_id=member.id, actor_user_id=admin_user.id, detail=f'days={days}')
    db.session.commit()
    return jsonify({'success': True, 'member': _serialize_member_profile(member)})


@app.route('/api/v1/admin/members/<int:member_id>/reactivate', methods=['POST'])
@jwt_required()
def reactivate_member_plan(member_id):
    admin_user, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    member = lock_for_booking(User, member.id)
    if member.plan_status != 'frozen':
        return build_error_response('El abono no está congelado', 400, 'validation_error')
    member.plan_status = plan_status_for(member.plan_end_date, 'active', local_now().date())
    normalize_user_class_credits(member)
    create_audit_log('subscription_reactivated', 'user', entity_id=member.id, actor_user_id=admin_user.id)
    db.session.commit()
    return jsonify({'success': True, 'member': _serialize_member_profile(member)})


def _branch_usage(branch):
    return {
        'members_count': User.query.filter_by(branch_id=branch.id, role='cliente').count(),
        'upcoming_classes': ClassSession.query.filter(
            ClassSession.branch_id == branch.id, ClassSession.is_active.is_(True), ClassSession.starts_at >= local_now()).count(),
    }


def _serialize_branch(branch):
    return {'id': branch.id, 'name': branch.name, 'address': branch.address, **_branch_usage(branch)}


def _get_branch_for_admin(branch_id):
    """Devuelve (admin, sucursal, None) o (None, None, error). 404 si es de otro gimnasio."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return None, None, forbidden
    branch = db.session.get(Branch, branch_id)
    if not branch or not branch.is_active or branch.gym_settings_id != get_gym_settings_for_user(admin_user).id:
        return None, None, build_error_response('Sucursal no encontrada', 404, 'not_found')
    return admin_user, branch, None


def _read_branch_data(gym_settings_id, exclude_id=None):
    """Devuelve (nombre, dirección, error)."""
    data = request.get_json(silent=True) or {}
    name = ' '.join(str(data.get('name') or '').split())
    address = str(data.get('address') or '').strip() or None
    if not name or len(name) > 60:
        return None, None, 'El nombre de la sucursal es obligatorio (máximo 60 caracteres)'
    if address and len(address) > 255:
        return None, None, 'La dirección es demasiado larga'
    if any(normalize_header(b.name) == normalize_header(name) and b.id != exclude_id for b in active_branches(gym_settings_id)):
        return None, None, 'Ya existe una sucursal con ese nombre'
    return name, address, None


def instructor_profiles(gym_settings_id):
    """Fichas activas del estudio por clave de nombre, para mostrar la especialidad junto a cada clase."""
    return {instructor_rules.name_key(i.name): i
            for i in Instructor.query.filter_by(gym_settings_id=gym_settings_id, is_active=True)}


def _serialize_instructor(instructor, upcoming=None):
    return {'id': instructor.id, 'name': instructor.name, 'specialties': list(instructor.specialties or []),
            'bio': instructor.bio or '', 'is_active': bool(instructor.is_active),
            'upcoming_classes': (upcoming or {}).get(instructor_rules.name_key(instructor.name), 0)}


def _gym_instructor_names(gym_id):
    """Nombres de profesor de los horarios semanales y de las clases que vienen (las pasadas guardan nombres viejos)."""
    since = local_now()
    names = [r[0] for r in db.session.query(ClassRecurrenceRule.instructor)
             .filter_by(gym_settings_id=gym_id, is_active=True).distinct()]
    names += [r[0] for r in db.session.query(ClassSession.instructor)
              .filter(ClassSession.gym_settings_id == gym_id, ClassSession.starts_at >= since).distinct()]
    found = {}
    for name in names:
        if not instructor_rules.is_placeholder(name):
            found.setdefault(instructor_rules.name_key(name), ' '.join(str(name).split()))
    return found


@app.route('/api/v1/admin/instructors', methods=['GET'])
@jwt_required()
def list_instructors():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    rows = Instructor.query.filter_by(gym_settings_id=gym.id).order_by(Instructor.name).all()
    now = local_now()
    upcoming = {}
    for (name,) in db.session.query(ClassSession.instructor).filter(
            ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
            ClassSession.starts_at >= now, ClassSession.starts_at < now + timedelta(days=7)):
        key = instructor_rules.name_key(name)
        upcoming[key] = upcoming.get(key, 0) + 1
    known = {instructor_rules.name_key(i.name) for i in rows}
    return jsonify({
        'instructors': [_serialize_instructor(i, upcoming) for i in rows],
        'without_profile': sorted(name for key, name in _gym_instructor_names(gym.id).items() if key not in known),
        'suggested_specialties': list(instructor_rules.SUGGESTED_SPECIALTIES),
    })


@app.route('/api/v1/admin/instructors', methods=['POST'])
@jwt_required()
def create_instructor():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    clean, errors = instructor_rules.validate_instructor(request.get_json(silent=True) or {})
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    key = instructor_rules.name_key(clean['name'])
    if any(instructor_rules.name_key(i.name) == key for i in Instructor.query.filter_by(gym_settings_id=gym.id)):
        return build_error_response('Ya hay una ficha con ese nombre', 409, 'conflict')
    instructor = Instructor(gym_settings_id=gym.id, **clean)
    db.session.add(instructor)
    db.session.flush()
    create_audit_log('instructor_created', 'instructor', instructor.id, actor_user_id=admin_user.id)
    db.session.commit()
    return jsonify({'success': True, 'instructor': _serialize_instructor(instructor)}), 201


@app.route('/api/v1/admin/instructors/<int:instructor_id>', methods=['PUT'])
@jwt_required()
def update_instructor(instructor_id):
    """Edita la ficha. Si cambia el nombre y rename_classes=true, también lo cambia en sus clases futuras y horarios."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    instructor = Instructor.query.filter_by(id=instructor_id, gym_settings_id=gym.id).first()
    if not instructor:
        return build_error_response('Profesor no encontrado', 404, 'not_found')
    data = request.get_json(silent=True) or {}
    clean, errors = instructor_rules.validate_instructor(data)
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    old_key, new_key = instructor_rules.name_key(instructor.name), instructor_rules.name_key(clean['name'])
    if new_key != old_key and any(instructor_rules.name_key(i.name) == new_key
                                  for i in Instructor.query.filter_by(gym_settings_id=gym.id)):
        return build_error_response('Ya hay una ficha con ese nombre', 409, 'conflict')
    renamed = 0
    if new_key != old_key and data.get('rename_classes'):
        now = local_now()
        items = (ClassSession.query.filter(ClassSession.gym_settings_id == gym.id, ClassSession.starts_at >= now).all()
                 + ClassRecurrenceRule.query.filter_by(gym_settings_id=gym.id).all())
        for item in items:
            if instructor_rules.name_key(item.instructor) == old_key:
                item.instructor = clean['name']
                renamed += 1
    instructor.name, instructor.bio, instructor.specialties = clean['name'], clean['bio'], clean['specialties']
    if 'is_active' in data:
        instructor.is_active = bool(data.get('is_active'))
    create_audit_log('instructor_updated', 'instructor', instructor.id, actor_user_id=admin_user.id,
                     detail=f'renamed_classes={renamed}')
    db.session.commit()
    return jsonify({'success': True, 'instructor': _serialize_instructor(instructor), 'renamed_classes': renamed})


@app.route('/api/v1/admin/instructors/<int:instructor_id>', methods=['DELETE'])
@jwt_required()
def delete_instructor(instructor_id):
    """Borra solo la ficha: las clases conservan el nombre del profesor."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    instructor = Instructor.query.filter_by(id=instructor_id, gym_settings_id=gym.id).first()
    if not instructor:
        return build_error_response('Profesor no encontrado', 404, 'not_found')
    db.session.delete(instructor)
    create_audit_log('instructor_deleted', 'instructor', instructor_id, actor_user_id=admin_user.id)
    db.session.commit()
    return jsonify({'success': True})


def _intake_recommendation(user, gym, answers):
    """Profes que mejor encajan con las respuestas, consejos y hasta tres clases con lugar para empezar."""
    teachers = [{'name': i.name, 'specialties': list(i.specialties or []), 'bio': i.bio or ''}
                for i in instructor_profiles(gym.id).values()]
    ranked = intake_rules.rank_instructors(answers, teachers)
    now = local_now()
    query = ClassSession.query.filter(
        ClassSession.gym_settings_id == gym.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= now + intake_rules.RECOMMEND_MIN_LEAD,
        ClassSession.starts_at <= now + intake_rules.RECOMMEND_AHEAD)
    branch_condition = visible_branch_filter(user, gym)
    if branch_condition is not None:
        query = query.filter(branch_condition)
    sessions = query.order_by(ClassSession.starts_at).all()
    ids = [s.id for s in sessions] or [0]
    active = ('confirmed', 'waitlist')
    booked = {r[0] for r in db.session.query(ClassBooking.session_id).filter(
        ClassBooking.session_id.in_(ids), ClassBooking.user_id == user.id, ClassBooking.status.in_(active))}
    if user.email:
        booked |= {r[0] for r in db.session.query(PublicClassBooking.session_id).filter(
            PublicClassBooking.session_id.in_(ids), PublicClassBooking.client_email == user.email,
            PublicClassBooking.status.in_(active))}
    taken = {}
    for model in (ClassBooking, PublicClassBooking):
        for session_id, count in (db.session.query(model.session_id, db.func.count(model.id))
                                  .filter(model.session_id.in_(ids), model.status == 'confirmed')
                                  .group_by(model.session_id)):
            taken[session_id] = taken.get(session_id, 0) + count
    candidates = [{'session_id': s.id, 'starts_at': s.starts_at, 'instructor': s.instructor, 'booked': s.id in booked,
                   'free': max(int(s.capacity or 0) - taken.get(s.id, 0), 0)} for s in sessions]
    chosen, time_ok = intake_rules.recommend_classes(answers, ranked, candidates, now)
    by_id = {s.id: s for s in sessions}
    branch_names = {b.id: b.name for b in active_branches(gym.id)} if len(active_branches(gym.id)) > 1 else {}
    return {
        'instructors': [{k: t[k] for k in ('name', 'specialties', 'bio', 'matched')} for t in ranked[:2]],
        'advice': intake_rules.advice(answers),
        'time_matched': time_ok,
        'classes': [{
            'session_id': c['session_id'],
            'class_type': by_id[c['session_id']].class_type,
            'instructor': c['instructor'],
            'branch_name': branch_names.get(by_id[c['session_id']].branch_id),
            'when': recovery_rules.when_label(c['starts_at'], now.date()),
            'free': c['free'],
        } for c in chosen],
    }


def _intake_payload(user, gym, row):
    return {
        'questions': [{**q, 'options': [{'value': k, 'label': v} for k, v in q['options'].items()]}
                      for q in intake_rules.QUESTIONS],
        'answers': row.answers() if row else None,
        'recommendation': _intake_recommendation(user, gym, row.answers()) if row else None,
    }


def _intake_member_and_gym():
    user = get_authenticated_user()
    if not user or (user.role or 'cliente') != 'cliente':
        return None, None, build_error_response('Solo para alumnas', 403, 'forbidden')
    gym = get_gym_settings_for_user(user)
    if not gym:
        return None, None, build_error_response('No estás en ningún estudio', 400, 'gym_not_configured')
    return user, gym, None


@app.route('/api/me/intake', methods=['GET'])
@jwt_required()
def get_my_intake():
    """«Primera visita»: las preguntas, lo que ya contestó y la recomendación."""
    user, gym, error = _intake_member_and_gym()
    if error:
        return error
    return jsonify(_intake_payload(user, gym, MemberIntake.query.filter_by(user_id=user.id).first()))


@app.route('/api/me/intake', methods=['POST', 'PUT'])
@jwt_required()
def save_my_intake():
    user, gym, error = _intake_member_and_gym()
    if error:
        return error
    clean, errors = intake_rules.validate_intake(request.get_json(silent=True) or {})
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    row = MemberIntake.query.filter_by(user_id=user.id).first()
    if not row:
        row = MemberIntake(user_id=user.id, gym_settings_id=gym.id)
        db.session.add(row)
    row.gym_settings_id = gym.id
    for key, value in clean.items():
        setattr(row, key, value)
    row.notes = clean['notes'] or None
    create_audit_log('intake_saved', 'user', entity_id=user.id, actor_user_id=user.id)
    db.session.commit()
    return jsonify({'success': True, **_intake_payload(user, gym, row)})


@app.route('/api/me/intake', methods=['DELETE'])
@jwt_required()
def delete_my_intake():
    """La alumna puede borrar sus respuestas cuando quiera."""
    user, _gym, error = _intake_member_and_gym()
    if error:
        return error
    MemberIntake.query.filter_by(user_id=user.id).delete()
    create_audit_log('intake_deleted', 'user', entity_id=user.id, actor_user_id=user.id)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/v1/admin/members/<int:member_id>/intake', methods=['GET'])
@jwt_required()
def get_member_intake(member_id):
    """Lo que contestó la alumna en «Primera visita», para el estudio y sus profes."""
    _admin, member, error = _get_member_for_admin(member_id)
    if error:
        return error
    row = MemberIntake.query.filter_by(user_id=member.id).first()
    return jsonify({'intake': {**intake_rules.summary(row.answers()),
                               'updated_at': row.updated_at.isoformat() if row.updated_at else None} if row else None})


def _holiday_sessions(holiday, active=True):
    """Clases del día del feriado que le corresponden (todas las sucursales o la suya) y que todavía no empezaron."""
    day_start = datetime.combine(holiday.date, datetime.min.time())
    query = ClassSession.query.filter(
        ClassSession.gym_settings_id == holiday.gym_settings_id,
        ClassSession.starts_at >= max(day_start, local_now()),
        ClassSession.starts_at < day_start + timedelta(days=1))
    if holiday.branch_id:
        query = query.filter(ClassSession.branch_id == holiday.branch_id)
    if active:
        query = query.filter(ClassSession.is_active.is_(True))
    return query.order_by(ClassSession.starts_at).all()


def apply_holiday(holiday):
    """Suspende las clases del feriado: devuelve las clases a las anotadas y las avisa. Retorna (suspendidas, afectadas)."""
    affected, count = [], 0
    for session in _holiday_sessions(holiday):
        affected += release_session_bookings(session)
        session.is_active = False
        session.holiday_id = holiday.id
        count += 1
    return count, affected


def _serialize_holiday(holiday, branch_names, suspended):
    return {'id': holiday.id, 'date': holiday.date.isoformat(), 'name': holiday.name,
            'branch_id': holiday.branch_id, 'branch_name': branch_names.get(holiday.branch_id),
            'suspended': suspended.get(holiday.id, 0)}


@app.route('/api/v1/admin/holidays', methods=['GET'])
@jwt_required()
def list_holidays():
    """Feriados del estudio de hoy en adelante (y los de este año ya pasados, para consulta)."""
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    today = local_now().date()
    rows = (StudioHoliday.query.filter(StudioHoliday.gym_settings_id == gym.id,
                                       StudioHoliday.date >= date(today.year, 1, 1))
            .order_by(StudioHoliday.date, StudioHoliday.branch_id).all())
    suspended = dict(db.session.query(ClassSession.holiday_id, db.func.count(ClassSession.id))
                     .filter(ClassSession.holiday_id.in_([h.id for h in rows]))
                     .group_by(ClassSession.holiday_id).all()) if rows else {}
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym.id)}
    upcoming = [h for h in holiday_rules.national_holidays(today.year) + holiday_rules.national_holidays(today.year + 1)
                if h['date'] >= today]
    loaded = {(h.date, h.branch_id) for h in rows}
    return jsonify({
        'today': today.isoformat(),
        'holidays': [_serialize_holiday(h, branch_names, suspended) for h in rows],
        'national_missing': [{'date': h['date'].isoformat(), 'name': h['name'], 'pending': h['pending']}
                             for h in upcoming if (h['date'], None) not in loaded],
    })


@app.route('/api/v1/admin/holidays', methods=['POST'])
@jwt_required()
def create_holiday():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    clean, errors = holiday_rules.validate_holiday(request.get_json(silent=True) or {}, local_now().date())
    if errors:
        return jsonify({'success': False, 'error': next(iter(errors.values())), 'errors': errors,
                        'code': 'validation_error'}), 400
    if clean['branch_id'] and not Branch.query.filter_by(id=clean['branch_id'], gym_settings_id=gym.id).first():
        return build_error_response('Sucursal no encontrada', 404, 'not_found')
    exists = StudioHoliday.query.filter_by(gym_settings_id=gym.id, date=clean['date'], branch_id=clean['branch_id']).first()
    if exists:
        return build_error_response('Ese día ya está cargado como feriado', 409, 'conflict')
    holiday = StudioHoliday(gym_settings_id=gym.id, created_by=admin_user.id, **clean)
    db.session.add(holiday)
    db.session.flush()
    count, affected = apply_holiday(holiday)
    refunded = sum(1 for item in affected if item['credit_refunded'])
    create_audit_log('studio_holiday_created', 'studio_holiday', holiday.id, actor_user_id=admin_user.id,
                     detail=f'date={holiday.date};branch={holiday.branch_id};suspended={count};released={len(affected)}')
    db.session.commit()
    return jsonify({'success': True, 'id': holiday.id, 'suspended': count, 'affected': affected,
                    'credits_refunded': refunded}), 201


@app.route('/api/v1/admin/holidays/national', methods=['POST'])
@jwt_required()
def load_national_holidays():
    """Carga de una los feriados nacionales que faltan (de hoy en adelante, del año pedido). Los «a confirmar» no."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    today = local_now().date()
    try:
        year = int((request.get_json(silent=True) or {}).get('year') or today.year)
    except (TypeError, ValueError):
        return build_error_response('Año inválido', 400, 'validation_error')
    if year not in (today.year, today.year + 1):
        return build_error_response('Elegí este año o el próximo', 400, 'validation_error')
    loaded = {h.date for h in StudioHoliday.query.filter_by(gym_settings_id=gym.id, branch_id=None)}
    added, suspended, affected = [], 0, []
    for item in holiday_rules.national_holidays(year):
        if item['pending'] or item['date'] < today or item['date'] in loaded:
            continue
        holiday = StudioHoliday(gym_settings_id=gym.id, date=item['date'], name=item['name'][:60], created_by=admin_user.id)
        db.session.add(holiday)
        db.session.flush()
        count, released = apply_holiday(holiday)
        suspended += count
        affected += released
        added.append({'date': item['date'].isoformat(), 'name': item['name'], 'suspended': count})
    create_audit_log('studio_holidays_national_loaded', 'studio_holiday', actor_user_id=admin_user.id,
                     detail=f'year={year};added={len(added)};suspended={suspended};released={len(affected)}')
    db.session.commit()
    return jsonify({'success': True, 'added': added, 'suspended': suspended, 'affected': affected,
                    'credits_refunded': sum(1 for item in affected if item['credit_refunded'])})


@app.route('/api/v1/admin/holidays/<int:holiday_id>', methods=['DELETE'])
@jwt_required()
def delete_holiday(holiday_id):
    """Borra el feriado y vuelven sus clases (las que todavía no pasaron), vacías: las reservas ya se devolvieron."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    holiday = StudioHoliday.query.filter_by(id=holiday_id, gym_settings_id=gym.id).first()
    if not holiday:
        return build_error_response('Feriado no encontrado', 404, 'not_found')
    restored = 0
    for session in ClassSession.query.filter_by(holiday_id=holiday.id).all():
        if session.starts_at > local_now():
            session.is_active = True
            restored += 1
        session.holiday_id = None
    db.session.delete(holiday)
    create_audit_log('studio_holiday_deleted', 'studio_holiday', holiday_id, actor_user_id=admin_user.id,
                     detail=f'restored={restored}')
    db.session.commit()
    materialize_recurring_class_sessions(gym.id, 84)  # clases que nunca se generaron por el feriado
    return jsonify({'success': True, 'restored': restored})


@app.route('/api/v1/admin/branches', methods=['GET'])
@jwt_required()
def list_branches():
    admin_user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    return jsonify({
        'success': True,
        'branches': [_serialize_branch(b) for b in active_branches(gym.id)],
        'unassigned': {
            'members': User.query.filter_by(gym_settings_id=gym.id, role='cliente', branch_id=None).count(),
            'classes': ClassSession.query.filter(
                ClassSession.gym_settings_id == gym.id, ClassSession.branch_id.is_(None),
                ClassSession.starts_at >= local_now()).count(),
        },
    })


@app.route('/api/v1/admin/branches', methods=['POST'])
@jwt_required()
def create_branch():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(admin_user)
    name, address, error = _read_branch_data(gym.id)
    if error:
        return build_error_response(error, 400, 'validation_error')
    branch = Branch(gym_settings_id=gym.id, name=name, address=address)
    db.session.add(branch)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return build_error_response('Ya existe una sucursal con ese nombre', 400, 'validation_error')
    create_audit_log('branch_created', 'branch', entity_id=branch.id, actor_user_id=admin_user.id, detail=f'name={name}')
    db.session.commit()
    return jsonify({'success': True, 'branch': _serialize_branch(branch)}), 201


@app.route('/api/v1/admin/branches/<int:branch_id>', methods=['PATCH'])
@jwt_required()
def update_branch(branch_id):
    admin_user, branch, error = _get_branch_for_admin(branch_id)
    if error:
        return error
    name, address, data_error = _read_branch_data(branch.gym_settings_id, exclude_id=branch.id)
    if data_error:
        return build_error_response(data_error, 400, 'validation_error')
    branch.name, branch.address = name, address
    create_audit_log('branch_updated', 'branch', entity_id=branch.id, actor_user_id=admin_user.id, detail=f'name={name}')
    db.session.commit()
    return jsonify({'success': True, 'branch': _serialize_branch(branch)})


@app.route('/api/v1/admin/branches/<int:branch_id>', methods=['DELETE'])
@jwt_required()
def delete_branch(branch_id):
    """Solo sin alumnos ni clases por venir. Se desactiva para conservar el historial."""
    admin_user, branch, error = _get_branch_for_admin(branch_id)
    if error:
        return error
    usage = _branch_usage(branch)
    has_rules = ClassRecurrenceRule.query.filter_by(branch_id=branch.id, is_active=True).first()
    if usage['members_count'] or usage['upcoming_classes'] or has_rules:
        return build_error_response(
            f'La sucursal tiene {usage["members_count"]} alumno(s) y {usage["upcoming_classes"]} clase(s) por venir: '
            'pasalos a otra antes de eliminarla', 409, 'conflict')
    branch.is_active = False
    create_audit_log('branch_deleted', 'branch', entity_id=branch.id, actor_user_id=admin_user.id, detail=f'name={branch.name}')
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/v1/admin/branches/<int:branch_id>/assign-unassigned', methods=['POST'])
@jwt_required()
def assign_unassigned_to_branch(branch_id):
    """Pasa a esta sucursal los alumnos o las clases que todavía no tienen ninguna."""
    admin_user, branch, error = _get_branch_for_admin(branch_id)
    if error:
        return error
    target = (request.get_json(silent=True) or {}).get('target')
    if target == 'members':
        count = User.query.filter_by(gym_settings_id=branch.gym_settings_id, role='cliente', branch_id=None).update(
            {User.branch_id: branch.id}, synchronize_session=False)
    elif target == 'classes':
        ClassRecurrenceRule.query.filter_by(gym_settings_id=branch.gym_settings_id, branch_id=None).update(
            {ClassRecurrenceRule.branch_id: branch.id}, synchronize_session=False)
        count = ClassSession.query.filter(
            ClassSession.gym_settings_id == branch.gym_settings_id, ClassSession.branch_id.is_(None),
            ClassSession.starts_at >= local_now()).update({ClassSession.branch_id: branch.id}, synchronize_session=False)
    else:
        return build_error_response('Indicá si son alumnos o clases', 400, 'validation_error')
    create_audit_log('branch_bulk_assigned', 'branch', entity_id=branch.id, actor_user_id=admin_user.id,
                     detail=f'target={target};count={count}')
    db.session.commit()
    return jsonify({'success': True, 'count': count})


# ---------------------------------------------------------------------------
# WhatsApp automático: aviso de vencimiento (API oficial de WhatsApp Cloud).
# ---------------------------------------------------------------------------
WHATSAPP_API_BASE = os.getenv('WHATSAPP_API_BASE', 'https://graph.facebook.com').rstrip('/')
WHATSAPP_GRAPH_VERSION = os.getenv('WHATSAPP_GRAPH_VERSION', 'v23.0')


def whatsapp_config_ready(config):
    return bool(config) and not missing_for_enable(config.phone_number_id, bool(config.access_token), config.template_name)


def send_whatsapp_template(config, to, params):
    """Manda la plantilla por la API de Meta. Devuelve (enviado, id del mensaje, error)."""
    url = f'{WHATSAPP_API_BASE}/{WHATSAPP_GRAPH_VERSION}/{config.phone_number_id}/messages'
    try:
        response = requests.post(
            url, json=build_template_message(to, config.template_name, config.template_language, params),
            headers={'Authorization': f'Bearer {config.access_token}'}, timeout=15)
    except requests.RequestException as exc:
        return False, None, f'No se pudo conectar con WhatsApp ({exc.__class__.__name__})'
    try:
        body = response.json()
    except ValueError:
        body = None
    return parse_send_response(response.status_code, body)


def _reminder_plan_name(member):
    current = MembershipContract.query.filter_by(user_id=member.id, status='current').order_by(MembershipContract.id.desc()).first()
    return current.name if current else member.plan


def expiry_reminder_candidates(gym_settings, days_before, today):
    """Alumnos con el abono vigente que vence dentro de `days_before` días y todavía sin renovación cargada."""
    renewed = db.session.query(MembershipContract.user_id).filter(MembershipContract.status == 'upcoming')
    return User.query.filter(
        User.gym_settings_id == gym_settings.id,
        User.role == 'cliente',
        User.plan_status == 'active',
        User.plan_end_date >= today,
        User.plan_end_date <= today + timedelta(days=days_before),
        ~User.id.in_(renewed),
    ).order_by(User.plan_end_date, User.id).all()


def send_expiry_reminders(gym_settings, config, now, force=False):
    """Manda los avisos de vencimiento pendientes de un gimnasio. Seguro de correr en paralelo y varias veces:
    cada aviso se reserva con una fila única (alumno, vencimiento) antes de llamar a Meta."""
    summary = {'sent': 0, 'failed': 0, 'skipped': 0, 'already': 0, 'reason': None}
    if not config or not config.enabled or not whatsapp_config_ready(config):
        summary['reason'] = 'disabled'
        return summary
    if not force and not is_send_time(now, config.send_hour):
        summary['reason'] = 'before_send_hour'
        return summary
    utc_now = datetime.utcnow()
    for member in expiry_reminder_candidates(gym_settings, config.days_before, now.date()):
        number = whatsapp_number(member.phone)
        row = (WhatsAppNotification.query
               .filter_by(user_id=member.id, kind=KIND_EXPIRY, reference_date=member.plan_end_date)
               .with_for_update(skip_locked=True).first())
        if row:
            retry_skipped = row.status == 'skipped' and number is not None  # Le corrigieron el celular.
            if not retry_skipped and not should_retry(row.status, row.attempts, row.last_attempt_at, utc_now):
                summary['already'] += 1
                db.session.rollback()
                continue
        else:
            row = WhatsAppNotification(gym_settings_id=gym_settings.id, user_id=member.id, kind=KIND_EXPIRY,
                                       reference_date=member.plan_end_date, phone=number, status='pending')
            db.session.add(row)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()  # Otro proceso lo tomó en este instante.
                summary['already'] += 1
                continue
        if not number:
            row.status, row.error = 'skipped', 'Celular vacío o inválido: corregilo en la ficha'
            summary['skipped'] += 1
            db.session.commit()
            continue
        params = reminder_params(member.name, _reminder_plan_name(member), gym_settings.gym_name, member.plan_end_date)
        ok, message_id, error = send_whatsapp_template(config, number, params)
        row.attempts = int(row.attempts or 0) + 1
        row.last_attempt_at = utc_now
        row.phone = number
        if ok:
            row.status, row.provider_message_id, row.error, row.sent_at = 'sent', message_id, None, datetime.utcnow()
            summary['sent'] += 1
        else:
            row.status, row.error = 'failed', error
            summary['failed'] += 1
        create_audit_log(f'whatsapp_reminder_{row.status}', 'whatsapp_notification', entity_id=row.id,
                         detail=f'user_id={member.id};plan_end_date={member.plan_end_date};attempt={row.attempts}')
        db.session.commit()
    return summary


def _whatsapp_config_for(gym_settings):
    return WhatsAppSettings.query.filter_by(gym_settings_id=gym_settings.id).first()


def _serialize_whatsapp(config, gym_settings):
    config = config or WhatsAppSettings(enabled=False, template_language=DEFAULT_LANGUAGE,
                                        days_before=DEFAULT_DAYS_BEFORE, send_hour=DEFAULT_SEND_HOUR)
    rows = (WhatsAppNotification.query.filter_by(gym_settings_id=gym_settings.id)
            .order_by(WhatsAppNotification.id.desc()).limit(30).all())
    names = {u.id: f"{u.name} {u.last_name or ''}".strip()
             for u in User.query.filter(User.id.in_([r.user_id for r in rows]))} if rows else {}
    return {
        'settings': {
            'enabled': bool(config.enabled),
            'phone_number_id': config.phone_number_id,
            'template_name': config.template_name,
            'template_language': config.template_language or DEFAULT_LANGUAGE,
            'days_before': config.days_before or DEFAULT_DAYS_BEFORE,
            'send_hour': DEFAULT_SEND_HOUR if config.send_hour is None else config.send_hour,
            'token_configured': bool(config.access_token),
            'token_hint': mask_token(config.access_token),
        },
        'missing': missing_for_enable(config.phone_number_id, bool(config.access_token), config.template_name),
        'recent': [{
            'id': r.id,
            'member_id': r.user_id,
            'member_name': names.get(r.user_id),
            'plan_end_date': r.reference_date.isoformat(),
            'status': r.status,
            'attempts': r.attempts,
            'error': r.error,
            'sent_at': r.sent_at.isoformat() if r.sent_at else None,
            'last_attempt_at': r.last_attempt_at.isoformat() if r.last_attempt_at else None,
        } for r in rows],
    }


@app.route('/api/v1/admin/whatsapp', methods=['GET'])
@jwt_required()
def get_whatsapp_settings():
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    return jsonify(_serialize_whatsapp(_whatsapp_config_for(gym_settings), gym_settings))


@app.route('/api/v1/admin/whatsapp', methods=['PUT'])
@jwt_required()
def update_whatsapp_settings():
    """Guarda los parámetros. El token solo se reemplaza si llega uno nuevo (o se borra con clear_token)."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return build_error_response('Datos inválidos', 400, 'validation_error')
    values, errors = validate_whatsapp_settings(data)
    token = str(data.get('access_token') or '').strip()
    if len(token) > 2000 or (token and any(ch.isspace() for ch in token)):
        errors['access_token'] = 'El token no parece válido: copialo entero, sin espacios.'

    config = _whatsapp_config_for(gym_settings)
    if not config:
        config = WhatsAppSettings(gym_settings_id=gym_settings.id)
        db.session.add(config)
    for key, value in values.items():
        setattr(config, key, value)
    if token:
        config.access_token = token
    elif parse_bool(data.get('clear_token')):
        config.access_token = None
    if config.enabled:
        missing = missing_for_enable(config.phone_number_id, bool(config.access_token), config.template_name)
        if missing:
            errors['enabled'] = 'Para activarlo falta cargar ' + ', '.join(missing) + '.'
    if errors:
        db.session.rollback()
        return jsonify({'success': False, 'error': ' '.join(errors.values()), 'code': 'validation_error',
                        'fields': errors, 'correlation_id': getattr(g, 'correlation_id', None)}), 400
    config.updated_by = admin_user.id
    changed = sorted(set(values) | ({'access_token'} if token or parse_bool(data.get('clear_token')) else set()))
    # Solo los nombres de los campos: el token no va al registro de auditoría.
    create_audit_log('whatsapp_settings_updated', 'gym_settings', entity_id=gym_settings.id,
                     actor_user_id=admin_user.id, detail='fields=' + ','.join(changed))
    db.session.commit()
    return jsonify({'success': True, **_serialize_whatsapp(config, gym_settings)})


@app.route('/api/v1/admin/whatsapp/test', methods=['POST'])
@jwt_required()
def send_whatsapp_test():
    """Manda la plantilla con datos de ejemplo a un número, para comprobar credenciales y plantilla."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    config = _whatsapp_config_for(gym_settings)
    if not whatsapp_config_ready(config):
        missing = missing_for_enable(*(config.phone_number_id, bool(config.access_token), config.template_name)
                                     if config else (None, False, None))
        return build_error_response('Falta cargar ' + ', '.join(missing), 400, 'whatsapp_not_configured')
    number = whatsapp_number((request.get_json(silent=True) or {}).get('phone'))
    if not number:
        return build_error_response('Celular inválido: cargalo con característica, ej. 264 555-1234', 400, 'validation_error')
    end = local_now().date() + timedelta(days=config.days_before or DEFAULT_DAYS_BEFORE)
    ok, message_id, error = send_whatsapp_template(
        config, number, reminder_params(admin_user.name, 'Abono de prueba', gym_settings.gym_name, end))
    create_audit_log('whatsapp_test_sent' if ok else 'whatsapp_test_failed', 'gym_settings', entity_id=gym_settings.id,
                     actor_user_id=admin_user.id, detail=f'to=***{number[-4:]}')
    db.session.commit()
    if not ok:
        return build_error_response(f'WhatsApp rechazó el envío: {error}', 502, 'whatsapp_error')
    return jsonify({'success': True, 'message_id': message_id, 'to': number})


@app.route('/api/v1/admin/whatsapp/run', methods=['POST'])
@jwt_required()
def run_whatsapp_reminders():
    """Manda ahora los avisos pendientes (sin esperar la hora configurada)."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    config = _whatsapp_config_for(gym_settings)
    if not config or not config.enabled:
        return build_error_response('Activá el aviso automático primero', 400, 'whatsapp_disabled')
    summary = send_expiry_reminders(gym_settings, config, local_now(), force=True)
    create_audit_log('whatsapp_reminders_run', 'gym_settings', entity_id=gym_settings.id, actor_user_id=admin_user.id,
                     detail=';'.join(f'{k}={v}' for k, v in summary.items() if k != 'reason'))
    db.session.commit()
    return jsonify({'success': True, 'summary': summary,
                    **_serialize_whatsapp(config, gym_settings)})


def _serialize_staff(user, branch_names):
    return {
        'id': user.id,
        'name': user.name,
        'last_name': user.last_name,
        'email': user.email,
        'phone': user.phone,
        'branch_id': user.branch_id,
        'branch_name': branch_names.get(user.branch_id),
        'active': user.app_access_enabled is not False,
        'created_at': user.created_at.isoformat() if user.created_at else None,
    }


def _staff_fields(data, gym_settings, creating):
    """Valida los datos de un usuario de recepción. Devuelve (cambios, errores por campo)."""
    profile_keys = [key for key in ('name', 'last_name', 'email', 'phone') if key in data or creating]
    changes, errors = validate_member_update({key: data.get(key) for key in profile_keys})
    if 'email' in changes and not changes['email']:
        errors['email'] = 'El email es obligatorio: lo usa para iniciar sesión.'
    if 'branch_id' in data:
        # Sin sucursal, recepción trabaja con todas.
        if data['branch_id'] in (None, ''):
            changes['branch_id'] = None
        else:
            branch = next((b for b in active_branches(gym_settings.id) if str(b.id) == str(data['branch_id'])), None)
            if branch:
                changes['branch_id'] = branch.id
            else:
                errors['branch_id'] = 'Sucursal inválida'
    if creating or data.get('password'):
        password_error = validate_new_password(data.get('password'))
        if password_error:
            errors['password'] = password_error
    if 'active' in data:
        changes['app_access_enabled'] = parse_bool(data['active'])
    return changes, errors


def _staff_fields_error(errors):
    return jsonify({
        'success': False,
        'error': ' '.join(errors.values()),
        'code': 'validation_error',
        'fields': errors,
        'correlation_id': getattr(g, 'correlation_id', None),
    }), 400


@app.route('/api/v1/admin/staff', methods=['GET'])
@jwt_required()
def list_staff():
    """Usuarios de recepción del gimnasio."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    staff = User.query.filter_by(gym_settings_id=gym_settings.id, role=STAFF_ROLE).order_by(User.name, User.id).all()
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    return jsonify({'staff': [_serialize_staff(user, branch_names) for user in staff]})


@app.route('/api/v1/admin/staff', methods=['POST'])
@jwt_required()
def create_staff():
    """Alta de un usuario de recepción: maneja turnos, alumnos, cobros y caja, sin tocar la configuración."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    endpoint = '/api/v1/admin/staff'
    replay, idempotency_key = replay_idempotent_response(endpoint, admin_user.id)
    if replay:
        return replay
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return build_error_response('Datos inválidos', 400, 'validation_error')
    data.setdefault('branch_id', None)
    changes, errors = _staff_fields(data, gym_settings, creating=True)
    changes.pop('app_access_enabled', None)
    if not errors.get('email') and User.query.filter_by(email=changes.get('email')).first():
        errors['email'] = 'El email ya está registrado'
    if errors:
        return _staff_fields_error(errors)

    user = User(
        **changes,
        password=bcrypt.generate_password_hash(data['password']).decode('utf-8'),
        avatar_initials=''.join(part[0] for part in changes['name'].split())[:2].upper() or 'R',
        role=STAFF_ROLE,
        gym_settings_id=gym_settings.id,
        app_access_enabled=True,
        plan=null(),
        plan_status='inactive',
    )
    db.session.add(user)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return build_error_response('El email ya está registrado', 409, 'conflict')
    create_audit_log('staff_user_created', 'user', entity_id=user.id, actor_user_id=admin_user.id,
                     detail=f'gym_settings_id={gym_settings.id};branch_id={user.branch_id}')
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    payload = {'success': True, 'staff': _serialize_staff(user, branch_names)}
    store_idempotent_response(idempotency_key, endpoint, admin_user.id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/v1/admin/staff/<int:staff_id>', methods=['PATCH'])
@jwt_required()
def update_staff(staff_id):
    """Edita datos, sucursal o contraseña de recepción, o le corta el acceso (active=false). No se borra: queda
    como autor de cobros y turnos."""
    admin_user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(admin_user)
    user = User.query.filter_by(id=staff_id, gym_settings_id=gym_settings.id, role=STAFF_ROLE).first()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return build_error_response('No hay cambios para guardar', 400, 'validation_error')
    changes, errors = _staff_fields(data, gym_settings, creating=False)
    if not errors.get('email') and changes.get('email') and changes['email'] != user.email:
        if User.query.filter(User.email == changes['email'], User.id != user.id).first():
            errors['email'] = 'El email ya está registrado'
    if errors:
        return _staff_fields_error(errors)

    changed = sorted(key for key, value in changes.items() if getattr(user, key) != value)
    for key in changed:
        setattr(user, key, changes[key])
    if data.get('password'):
        user.password = bcrypt.generate_password_hash(data['password']).decode('utf-8')
        changed.append('password')
    if data.get('password') or changes.get('app_access_enabled') is False:
        revoke_sessions(user)
    if changed:
        create_audit_log('staff_user_updated', 'user', entity_id=user.id, actor_user_id=admin_user.id,
                         detail='fields=' + ','.join(changed))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return build_error_response('El email ya está registrado', 409, 'conflict')
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    return jsonify({'success': True, 'changed_fields': changed, 'staff': _serialize_staff(user, branch_names)})


@app.route('/api/admin/dashboard', methods=['GET'])
@jwt_required()
def get_admin_dashboard():
    user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(user)

    user_query = User.query.filter(User.role != STAFF_ROLE)
    if gym_settings:
        user_query = user_query.filter(User.gym_settings_id == gym_settings.id)

    total_users = user_query.count()
    active_users = user_query.filter(User.plan_status == 'active').count()

    invoice_query = db.session.query(Invoice).join(User, Invoice.user_id == User.id)
    if gym_settings:
        invoice_query = invoice_query.filter(User.gym_settings_id == gym_settings.id)

    total_invoices = invoice_query.count()
    total_revenue = sum(inv.amount or 0 for inv in invoice_query.filter(Invoice.status == 'paid').all())
    total_routines = Routine.query.count()

    classes_query = ClassSession.query
    if gym_settings:
        classes_query = classes_query.filter(ClassSession.gym_settings_id == gym_settings.id)
    total_classes = classes_query.count()

    member_bookings_query = db.session.query(ClassBooking).join(ClassSession, ClassBooking.session_id == ClassSession.id)
    public_bookings_query = db.session.query(PublicClassBooking).join(ClassSession, PublicClassBooking.session_id == ClassSession.id)
    if gym_settings:
        member_bookings_query = member_bookings_query.filter(ClassSession.gym_settings_id == gym_settings.id)
        public_bookings_query = public_bookings_query.filter(ClassSession.gym_settings_id == gym_settings.id)

    total_member_bookings = member_bookings_query.count()
    total_public_bookings = public_bookings_query.count()
    total_bookings = total_member_bookings + total_public_bookings

    cancellation_since = datetime.utcnow() - timedelta(days=30)
    cancellation_query = AuditLog.query.filter(
        AuditLog.action.in_(['class_session_booking_cancelled', 'public_class_booking_cancelled', 'class_booking_cancelled_by_gym']),
        AuditLog.created_at >= cancellation_since,
    )
    if gym_settings:
        cancellation_query = cancellation_query.join(User, AuditLog.actor_user_id == User.id).filter(
            db.or_(User.gym_settings_id == gym_settings.id, User.id == gym_settings.admin_id))

    cancelled_bookings_30d = cancellation_query.count()

    recent_users = user_query.order_by(User.created_at.desc()).limit(5).all()
    
    return jsonify({
        'stats': {
            'total_users': total_users,
            'active_users': active_users,
            'total_invoices': total_invoices,
            'total_revenue': total_revenue,
            'total_routines': total_routines,
            'total_classes': total_classes,
            'total_bookings': total_bookings,
            'cancelled_bookings_30d': cancelled_bookings_30d,
            'billing_total': total_revenue,
        },
        'recent_users': [{
            'id': u.id,
            'name': u.name,
            'email': u.email,
            'plan': u.plan,
            'plan_status': u.plan_status
        } for u in recent_users]
    })


@app.route('/api/v1/admin/overview', methods=['GET'])
@jwt_required()
def get_admin_overview():
    """Resumen del estudio: ocupación de los próximos 7 días, clases de hoy, ingresos del mes y alumnos."""
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym_settings = get_gym_settings_for_user(user)
    materialize_recurring_class_sessions(gym_settings.id, 84)
    now = local_now()
    today = now.date()
    start = datetime.combine(today, datetime.min.time())

    sessions = ClassSession.query.filter(
        ClassSession.gym_settings_id == gym_settings.id,
        ClassSession.is_active.is_(True),
        ClassSession.starts_at >= start,
        ClassSession.starts_at < start + timedelta(days=7),
    ).order_by(ClassSession.starts_at, ClassSession.id).all()
    sessions = [s for s in sessions if staff_sees_branch(user, gym_settings, s.branch_id)]
    ids = [s.id for s in sessions]
    booked = {}
    for model in (ClassBooking, PublicClassBooking):
        rows = (db.session.query(model.session_id, db.func.count(model.id))
                .filter(model.session_id.in_(ids), model.status == 'confirmed').group_by(model.session_id).all()) if ids else []
        for session_id, count in rows:
            booked[session_id] = booked.get(session_id, 0) + count
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=gym_settings.id)}
    items = [{'day': s.starts_at.date(), 'capacity': s.capacity, 'booked': booked.get(s.id, 0),
              'branch': branch_names.get(s.branch_id), 'class_type': s.class_type} for s in sessions]
    week = overview_rules.occupancy_by_day(items, today)
    week_capacity = sum(d['capacity'] for d in week)
    week_booked = sum(d['booked'] for d in week)
    today_sessions = [{
        'id': s.id, 'time': s.starts_at.strftime('%H:%M'), 'class_type': s.class_type, 'instructor': s.instructor,
        'branch_name': branch_names.get(s.branch_id), 'capacity': s.capacity, 'booked': booked.get(s.id, 0),
        'started': s.starts_at <= now,
    } for s in sessions if s.starts_at.date() == today]

    member_query = User.query.filter(User.gym_settings_id == gym_settings.id, User.role == 'cliente')
    limit = staff_branch_id(user, gym_settings)
    if limit:
        member_query = member_query.filter(db.or_(User.branch_id == limit, User.branch_id.is_(None)))
    counts = {'al_dia': 0, 'por_renovar': 0, 'sin_clases': 0, 'sin_abono': 0}
    for member in member_query.all():
        counts[overview_rules.member_status({
            'plan_status': member.plan_status, 'plan_end_date': member.plan_end_date,
            'class_credits': member.class_credits, 'unlimited': user_has_unlimited_classes(member, today)}, today)] += 1

    # Ausencias de los últimos 7 días, solo sobre lo que el estudio marcó en Turnos.
    past = ClassSession.query.with_entities(ClassSession.id, ClassSession.branch_id).filter(
        ClassSession.gym_settings_id == gym_settings.id, ClassSession.is_active.is_(True),
        ClassSession.starts_at >= start - timedelta(days=7), ClassSession.starts_at <= now).all()
    past_ids = [row.id for row in past if staff_sees_branch(user, gym_settings, row.branch_id)]
    marks = []
    for model in (ClassBooking, PublicClassBooking):
        if past_ids:
            marks += [row[0] for row in db.session.query(model.attended).filter(
                model.session_id.in_(past_ids), model.status == 'confirmed', model.attended.isnot(None))]

    income = None
    if user.role == 'admin':
        # Cobros e ingresos del mes, sin anulados (egresos aparte en Caja).
        month_start = today.replace(day=1)
        income = money(db.session.query(db.func.coalesce(db.func.sum(Payment.amount), 0)).filter(
            Payment.gym_settings_id == gym_settings.id, Payment.voided_at.is_(None),
            Payment.kind.in_(('payment', 'income')), Payment.paid_on >= month_start, Payment.paid_on <= today).scalar())
    db.session.commit()
    return jsonify({
        'success': True,
        'today': today.isoformat(),
        'week': {'capacity': week_capacity, 'booked': week_booked,
                 'percent': overview_rules.percent(week_booked, week_capacity), 'days': week},
        'by_branch': overview_rules.occupancy_by_group(items, 'branch') if len(branch_names) > 1 else [],
        'by_class_type': overview_rules.occupancy_by_group(items, 'class_type'),
        'today_sessions': today_sessions,
        'bookings_today': sum(s['booked'] for s in today_sessions),
        'income_month': income,
        'absences': {'percent': overview_rules.absence_percent(marks), 'marked': len(marks)},
        'members': {**counts, 'active': counts['al_dia'] + counts['por_renovar'] + counts['sin_clases']},
    })


@app.route('/api/v1/admin/morning-summary', methods=['GET'])
@jwt_required()
def get_morning_summary():
    """«Buen día»: lo importante de hoy para el estudio, en pocos renglones."""
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    gym = get_gym_settings_for_user(user)
    summary = build_morning_summary(user, gym, local_now())
    db.session.commit()
    return jsonify({'success': True, **summary})


@app.route('/api/admin/invoices', methods=['GET'])
@jwt_required()
def get_all_invoices():
    user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(user)

    invoice_query = db.session.query(Invoice).join(User, Invoice.user_id == User.id)
    if gym_settings:
        invoice_query = invoice_query.filter(User.gym_settings_id == gym_settings.id)

    invoices = invoice_query.order_by(Invoice.date.desc()).all()
    return jsonify({
        'invoices': [{
            'id': inv.id,
            'user_id': inv.user_id,
            'invoice_number': inv.invoice_number,
            'date': inv.date.isoformat() if inv.date else None,
            'description': inv.description,
            'amount': inv.amount,
            'status': inv.status,
            'payment_method': inv.payment_method
        } for inv in invoices]
    })


@app.route('/api/admin/schedules-config', methods=['GET'])
@jwt_required()
def get_schedules_config():
    user, forbidden = require_admin_or_403()
    if forbidden:
        return forbidden

    gym_settings = get_gym_settings_for_user(user)
    query = ClassSession.query.filter(ClassSession.starts_at >= local_now())
    if gym_settings:
        query = query.filter(ClassSession.gym_settings_id == gym_settings.id)
    sessions = query.order_by(ClassSession.starts_at.asc()).all()

    rooms_map = {}
    class_types_map = {}
    day_names = ['Domingo', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado']
    schedule_map = {idx: {'day': idx, 'name': day_names[idx], 'classes': []} for idx in range(7)}

    for session in sessions:
        room_key = (session.room or '').strip() or 'sala'
        if room_key not in rooms_map:
            rooms_map[room_key] = {
                'id': room_key.lower().replace(' ', '_'),
                'name': room_key,
                'capacity': session.capacity or 0,
            }
        elif (session.capacity or 0) > rooms_map[room_key]['capacity']:
            rooms_map[room_key]['capacity'] = session.capacity or 0

        class_key = (session.class_type or '').strip() or 'clase'
        if class_key not in class_types_map:
            class_types_map[class_key] = {
                'id': class_key.lower().replace(' ', '_'),
                'name': class_key,
                'duration': 60,
            }

        weekday_js = (session.starts_at.weekday() + 1) % 7
        schedule_map[weekday_js]['classes'].append({
            'time': session.starts_at.strftime('%H:%M'),
            'type': class_types_map[class_key]['id'],
            'room': rooms_map[room_key]['id'],
            'instructor': session.instructor,
        })

    for day_entry in schedule_map.values():
        day_entry['classes'].sort(key=lambda c: c['time'])

    return jsonify({
        'rooms': list(rooms_map.values()),
        'class_types': list(class_types_map.values()),
        'schedule': [schedule_map[idx] for idx in range(7)]
    })


@app.route('/api/gymia/chat', methods=['POST'])
@jwt_required()
def gymia_chat():
    try:
        data = request.json
        user_message = data.get('message', '')
        
        if not user_message:
            return jsonify({'error': 'Mensaje vacío'}), 400
        
        api_key = os.getenv('GEMINI_API_KEY')
        
        if not api_key:
            return jsonify({
                'response': 'Lo siento, el servicio de IA no está configurado. Por favor, contacta al administrador.',
                'error': 'missing_api_key'
            }), 503
        
        prompt = f"""Eres {ASSISTANT_NAME}, una asistente virtual especializada en entrenamiento, pilates y bienestar. Tu rol es ayudar a los usuarios del gimnasio con:
- Rutinas de ejercicios
- Nutrición y dieta
- Consejos de entrenamiento
- Motivación
- Progreso fitness

Responde siempre en español, de forma amigable y motivadora. Si no estás seguro de algo, sé honesto.

Usuario: {user_message}
{ASSISTANT_NAME}:"""
        
        url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}'
        
        payload = {
            'contents': [{
                'parts': [{'text': prompt}]
            }],
            'generationConfig': {
                'temperature': 0.7,
                'maxOutputTokens': 500
            }
        }
        
        headers = {'Content-Type': 'application/json'}
        
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            try:
                gemini_response = result['candidates'][0]['content']['parts'][0]['text']
                return jsonify({'response': gemini_response})
            except (KeyError, IndexError):
                return jsonify({'response': 'No pude generar una respuesta. Intenta de nuevo.'}), 500
        else:
            return jsonify({
                'error': 'gemini_error',
                'message': 'Error al comunicarse con Gemini'
            }), 500
            
    except requests.exceptions.Timeout:
        return jsonify({
            'response': 'La solicitud tardó demasiado. Por favor, intenta de nuevo.'
        }), 504
    except Exception as e:
        return jsonify({
            'response': f'Ocurrió un error: {str(e)}'
        }), 500


def _support_can_access(conversation, user):
    if not conversation or not user:
        return False
    if user.role == 'admin':
        admin_gym = get_gym_settings_for_user(user)
        return bool(admin_gym and conversation.gym_settings_id == admin_gym.id and conversation.help_type == 'gym')
    return conversation.client_user_id == user.id


def _serialize_support_conversation(conversation):
    client = User.query.get(conversation.client_user_id)
    latest_message = SupportMessage.query.filter_by(conversation_id=conversation.id).order_by(SupportMessage.created_at.desc()).first()
    return {
        'id': conversation.id,
        'help_type': conversation.help_type,
        'status': conversation.status,
        'gym_settings_id': conversation.gym_settings_id,
        'client_user': {
            'id': client.id,
            'name': client.name,
            'email': client.email,
        } if client else None,
        'latest_message': latest_message.message if latest_message else None,
        'latest_message_at': latest_message.created_at.isoformat() if latest_message else None,
        'created_at': conversation.created_at.isoformat() if conversation.created_at else None,
    }


@app.route('/api/gymia/support/conversations', methods=['POST'])
@jwt_required()
def create_support_conversation():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')
    if user.role != 'cliente':
        return build_error_response('Solo clientes pueden iniciar solicitudes de ayuda', 403, 'forbidden')

    data = request.json or {}
    help_type = (data.get('help_type') or '').strip().lower()
    if help_type not in {'gym', 'technical'}:
        return build_error_response('Tipo de ayuda inválido', 400, 'validation_error')

    gym_settings_id = user.gym_settings_id if help_type == 'gym' else None
    if help_type == 'gym' and not gym_settings_id:
        return build_error_response('No se pudo identificar el gimnasio del cliente', 400, 'validation_error')

    existing = SupportConversation.query.filter_by(
        client_user_id=user.id,
        help_type=help_type,
        status='open',
        gym_settings_id=gym_settings_id,
    ).first()
    if existing:
        return jsonify({'success': True, 'conversation': _serialize_support_conversation(existing), 'created': False})

    conversation = SupportConversation(
        client_user_id=user.id,
        help_type=help_type,
        gym_settings_id=gym_settings_id,
        status='open',
    )
    db.session.add(conversation)
    db.session.flush()

    opening_message = 'Solicitud de ayuda técnica creada. Un desarrollador te responderá por este chat.' if help_type == 'technical' else 'Solicitud enviada al gimnasio. Un administrador te responderá por este chat.'
    db.session.add(SupportMessage(
        conversation_id=conversation.id,
        sender_user_id=user.id,
        message=opening_message,
    ))
    create_audit_log(
        'support_conversation_created',
        'support_conversation',
        conversation.id,
        actor_user_id=user.id,
        detail=f'help_type={help_type};gym_settings_id={gym_settings_id}',
    )
    db.session.commit()

    return jsonify({'success': True, 'conversation': _serialize_support_conversation(conversation), 'created': True}), 201


@app.route('/api/gymia/support/conversations', methods=['GET'])
@jwt_required()
def list_support_conversations():
    user = get_authenticated_user()
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    if user.role == 'admin':
        admin_gym = get_gym_settings_for_user(user)
        if not admin_gym:
            return jsonify({'conversations': []})
        query = SupportConversation.query.filter_by(gym_settings_id=admin_gym.id, help_type='gym').order_by(SupportConversation.updated_at.desc())
    else:
        query = SupportConversation.query.filter_by(client_user_id=user.id).order_by(SupportConversation.updated_at.desc())

    conversations = query.all()
    return jsonify({'conversations': [_serialize_support_conversation(conv) for conv in conversations]})


@app.route('/api/gymia/support/conversations/<int:conversation_id>/messages', methods=['GET'])
@jwt_required()
def list_support_messages(conversation_id):
    user = get_authenticated_user()
    conversation = SupportConversation.query.get(conversation_id)
    if not _support_can_access(conversation, user):
        return build_error_response('Conversación no encontrada o sin acceso', 404, 'not_found')

    messages = SupportMessage.query.filter_by(conversation_id=conversation_id).order_by(SupportMessage.created_at.asc()).all()
    sender_cache = {}
    payload = []
    for message in messages:
        sender = sender_cache.get(message.sender_user_id)
        if sender is None:
            sender = User.query.get(message.sender_user_id)
            sender_cache[message.sender_user_id] = sender
        payload.append({
            'id': message.id,
            'conversation_id': message.conversation_id,
            'sender_user_id': message.sender_user_id,
            'sender_name': sender.name if sender else 'Usuario',
            'sender_role': sender.role if sender else 'cliente',
            'message': message.message,
            'created_at': message.created_at.isoformat() if message.created_at else None,
        })

    return jsonify({'messages': payload})


@app.route('/api/gymia/support/conversations/<int:conversation_id>/messages', methods=['POST'])
@jwt_required()
def send_support_message(conversation_id):
    user = get_authenticated_user()
    conversation = SupportConversation.query.get(conversation_id)
    if not _support_can_access(conversation, user):
        return build_error_response('Conversación no encontrada o sin acceso', 404, 'not_found')

    data = request.json or {}
    message_text = (data.get('message') or '').strip()
    if not message_text:
        return build_error_response('Mensaje vacío', 400, 'validation_error')

    message = SupportMessage(
        conversation_id=conversation_id,
        sender_user_id=user.id,
        message=message_text,
    )
    conversation.updated_at = datetime.utcnow()
    db.session.add(message)
    db.session.commit()

    return jsonify({
        'success': True,
        'message': {
            'id': message.id,
            'conversation_id': conversation_id,
            'sender_user_id': user.id,
            'sender_name': user.name,
            'sender_role': user.role,
            'message': message.message,
            'created_at': message.created_at.isoformat() if message.created_at else None,
        },
    }), 201


@app.route('/api/gym/settings', methods=['GET'])
@jwt_required()
def get_gym_settings():
    user_id = int(get_jwt_identity())
    viewer = db.session.get(User, user_id)
    settings = None
    # Un admin ve su gimnasio aunque no sea el dueño (otro admin del mismo estudio);
    # recepción ve el nombre y los colores de su gimnasio (solo lectura).
    if viewer and (viewer.role == 'admin' or is_active_staff(viewer)):
        settings = get_gym_settings_for_user(viewer)
    
    if not settings:
        return jsonify({
            'gym_name': '',
            'gym_subdomain': '',
            'address': '',
            'phone': '',
            'email': '',
            'logo_url': '',
            'primary_color': '#1a5f66',
            'secondary_color': '#e68a00',
            'cancel_without_penalty_hours': 1,
            'members_can_use_all_branches': False,
            'cash_per_branch': False,
        })
    
    return jsonify({
        'gym_name': settings.gym_name,
        'gym_subdomain': settings.gym_subdomain,
        'address': settings.address,
        'phone': settings.phone,
        'email': settings.email,
        'logo_url': settings.logo_url,
        'primary_color': settings.primary_color,
        'secondary_color': settings.secondary_color,
        'cancel_without_penalty_hours': max(int(1 if settings.cancel_without_penalty_hours is None else settings.cancel_without_penalty_hours), 0),
        'members_can_use_all_branches': bool(settings.members_can_use_all_branches),
        'cash_per_branch': bool(settings.cash_per_branch),
    })


@app.route('/api/gym/settings', methods=['PUT'])
@jwt_required()
def update_gym_settings():
    user, forbidden = require_admin_or_403(require_gym=False)
    if forbidden:
        return forbidden
    user_id = user.id
    
    data = request.json
    settings = get_gym_settings_for_user(user)
    
    if not settings:
        settings = GymSettings(admin_id=user_id)
        db.session.add(settings)
    
    if 'gym_name' in data: settings.gym_name = data['gym_name']
    if 'gym_subdomain' in data: settings.gym_subdomain = data['gym_subdomain']
    if 'address' in data: settings.address = data['address']
    if 'phone' in data: settings.phone = data['phone']
    if 'email' in data: settings.email = data['email']
    if 'logo_url' in data: settings.logo_url = data['logo_url']
    if 'primary_color' in data: settings.primary_color = data['primary_color']
    if 'secondary_color' in data: settings.secondary_color = data['secondary_color']
    if 'members_can_use_all_branches' in data:
        settings.members_can_use_all_branches = parse_bool(data['members_can_use_all_branches'])
    if 'cash_per_branch' in data:
        settings.cash_per_branch = parse_bool(data['cash_per_branch'])
    if 'cancel_without_penalty_hours' in data:
        try:
            settings.cancel_without_penalty_hours = max(int(data.get('cancel_without_penalty_hours')), 0)
        except (TypeError, ValueError):
            return build_error_response('Horas de cancelación sin penalidad inválidas', 400, 'validation_error')
    
    settings.updated_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({'success': True, 'settings': {
        'gym_name': settings.gym_name,
        'gym_subdomain': settings.gym_subdomain,
        'address': settings.address,
        'phone': settings.phone,
        'email': settings.email,
        'cancel_without_penalty_hours': max(int(1 if settings.cancel_without_penalty_hours is None else settings.cancel_without_penalty_hours), 0),
        'members_can_use_all_branches': bool(settings.members_can_use_all_branches),
        'cash_per_branch': bool(settings.cash_per_branch),
    }})


@app.route('/api/gym/classes', methods=['GET'])
def get_gym_classes():
    requested_subdomain = request.args.get('subdomain', '').strip().lower()
    settings = get_gym_settings_for_subdomain(requested_subdomain) if requested_subdomain else GymSettings.query.first()

    # Public reservations: show sessions for the next 30 days, grouped by calendar date.
    now_local = local_now()
    until_local = now_local + timedelta(days=30)

    if settings:
        materialize_recurring_class_sessions(settings.id, 30)

    query = ClassSession.query.filter(
        ClassSession.starts_at >= now_local,
        ClassSession.starts_at < until_local,
        ClassSession.is_active.is_(True),
    )
    if settings:
        query = query.filter(ClassSession.gym_settings_id == settings.id)

    # Página pública: sin sesión se muestran todas; un alumno ve las de su sucursal.
    branch_names = {b.id: b.name for b in Branch.query.filter_by(gym_settings_id=settings.id)} if settings else {}
    try:
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
    except Exception:
        identity = None  # Token vencido o inválido: se lo trata como visitante.
    branch_missing = False
    viewer = db.session.get(User, int(identity)) if identity else None
    if viewer and settings and viewer.role != 'admin' and viewer.gym_settings_id == settings.id:
        branch_filter = visible_branch_filter(viewer, settings)
        if branch_filter is not None:
            query = query.filter(branch_filter)
            branch_missing = not viewer.branch_id

    class_sessions = query.order_by(ClassSession.starts_at.asc()).all()

    grouped = {}
    profiles = instructor_profiles(settings.id) if settings else {}
    for session in class_sessions:
        date_key = session.starts_at.date().isoformat() if session.starts_at else None
        if not date_key:
            continue

        confirmed_count = ClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        public_reserved = PublicClassBooking.query.filter_by(session_id=session.id, status='confirmed').count()
        available = max(session.capacity - confirmed_count - public_reserved, 0)

        grouped.setdefault(date_key, []).append({
            'session_id': session.id,
            'time': session.starts_at.strftime('%H:%M'),
            'type': session.class_type,
            'duration': 60,
            'instructor': session.instructor,
            'instructor_specialties': list(getattr(profiles.get(instructor_rules.name_key(session.instructor)),
                                                   'specialties', None) or []),
            'branch_id': session.branch_id,
            'branch_name': branch_names.get(session.branch_id),
            'spots': session.capacity,
            'available': available,
        })

    # Ensure stable ordering
    grouped_days = []
    for date_key in sorted(grouped.keys()):
        grouped_days.append({
            'date': date_key,
            'classes': grouped[date_key],
        })

    return jsonify({
        'gym_name': settings.gym_name if settings else 'Gimnasio',
        'gym_subdomain': settings.gym_subdomain if settings else requested_subdomain,
        'classes': grouped_days,
        'branch_missing': branch_missing,
    })


@app.route('/api/gym/classes/book', methods=['POST'])
@jwt_required()
def book_gym_class():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    data = request.json or {}
    # La clase siempre se identifica por id: con tipo/día/hora sueltos no se podían controlar cupo ni sucursal.
    try:
        session_id = int(data.get('session_id'))
    except (TypeError, ValueError):
        return build_error_response('Elegí una clase', 400, 'validation_error')
    client_name = (data.get('client_name') or f"{user.name} {user.last_name or ''}").strip()
    client_email = user.email
    client_phone = data.get('client_phone')

    replay, idempotency_key = replay_idempotent_response('/api/gym/classes/book', user_id)
    if replay:
        return replay

    session = lock_for_booking(ClassSession, session_id)
    if not session or not session.starts_at:
        return build_error_response('Clase no encontrada', 404, 'not_found')
    # El gimnasio sale del usuario, no del subdominio que manda el navegador.
    user_gym = get_gym_settings_for_user(user)
    if not user_gym or session.gym_settings_id != user_gym.id:
        return build_error_response('No podés reservar una clase de otro gimnasio', 403, 'forbidden')
    if getattr(session, 'is_active', True) is False:
        return build_error_response('La clase está deshabilitada', 400, 'validation_error')
    if session.starts_at <= local_now():
        return build_error_response('La clase ya empezó', 400, 'validation_error')

    gym_settings_id = session.gym_settings_id
    class_type = session.class_type
    day = session.starts_at.date().isoformat()
    time = session.starts_at.strftime('%H:%M')
    if not client_name or not client_email:
        return build_error_response('Datos incompletos', 400, 'validation_error')

    duplicate_query = PublicClassBooking.query.filter_by(client_email=client_email, session_id=session_id)
    duplicate_booking = duplicate_query.first()
    if not duplicate_booking:
        # Puede haberlo anotado el gimnasio desde la computadora.
        gym_booking = ClassBooking.query.filter_by(session_id=session.id, user_id=user.id).first()
        if gym_booking:
            return jsonify({
                'success': True,
                'duplicate': True,
                'booking': {'id': gym_booking.id, 'session_id': session.id, 'status': gym_booking.status},
                'message': f'Ya estás en la lista de {class_type} el {day} a las {time}',
            }), 200
    if duplicate_booking:
        duplicate_payload = {
            'id': duplicate_booking.id,
            'session_id': duplicate_booking.session_id,
            'class_type': duplicate_booking.class_type,
            'day': duplicate_booking.day,
            'time': duplicate_booking.time,
            'client_name': duplicate_booking.client_name,
            'client_email': duplicate_booking.client_email,
            'client_phone': duplicate_booking.client_phone,
            'status': duplicate_booking.status,
            'created_at': duplicate_booking.created_at.isoformat() if duplicate_booking.created_at else None,
        }
        return jsonify({
            'success': True,
            'duplicate': True,
            'booking': duplicate_payload,
            'message': f'Ya tenías una reserva confirmada para {class_type} el {day} a las {time}'
        }), 200
    
    class_date = session.starts_at.date()
    user = lock_for_booking(User, user.id)
    rule_error = get_branch_error(user, session) or get_booking_error(user, class_date)
    if rule_error:
        return build_error_response(rule_error, 400, 'validation_error')

    booking = PublicClassBooking(
        session_id=session_id,
        class_type=class_type,
        day=str(day),
        time=time,
        client_name=client_name,
        client_email=client_email,
        client_phone=client_phone,
        status='confirmed',
        gym_settings_id=gym_settings_id,
    )

    if confirmed_bookings_count(session.id) >= session.capacity:
        booking.status = 'waitlist'
        booking.waitlist_position = PublicClassBooking.query.filter_by(session_id=session.id, status='waitlist').count() + 1

    if booking.status == 'confirmed':
        _error, booking.credit_source = consume_user_class_credit(user, class_date)

    db.session.add(booking)
    create_audit_log('public_class_booking_created', 'public_class_booking', actor_user_id=user.id, detail=f'session_id={booking.session_id};status={booking.status}')
    db.session.commit()
    status_message = (
        f'¡Reserva confirmada! Te esperamos en {class_type} el {day} a las {time}'
        if booking.status == 'confirmed'
        else f'La clase está completa. Quedaste en lista de espera para {class_type} el {day} a las {time}'
    )

    response_booking = {
        'id': booking.id,
        'session_id': booking.session_id,
        'class_type': booking.class_type,
        'day': booking.day,
        'time': booking.time,
        'client_name': booking.client_name,
        'client_email': booking.client_email,
        'client_phone': booking.client_phone,
        'status': booking.status,
        'created_at': booking.created_at.isoformat() if booking.created_at else None,
    }
    
    unlimited = user_has_unlimited_classes(user, class_date)
    payload = {
        'success': True,
        'booking': response_booking,
        'message': status_message,
        'credits_left': None if unlimited else max(int(user.class_credits or 0), 0),
        # Para avisarle en el momento que reservó su última clase paga y que renueve.
        'last_paid_class': booking.status == 'confirmed' and recovery_rules.is_last_paid_class(
            booking.credit_source, user.class_credits, unlimited,
            [c.credits_left if c.credits_total is not None else None for c in upcoming_contracts(user)]),
    }
    store_idempotent_response(idempotency_key, '/api/gym/classes/book', user_id, payload, 201)
    db.session.commit()
    return jsonify(payload), 201


@app.route('/api/gym/classes/book/<int:booking_id>', methods=['DELETE'])
@jwt_required()
def cancel_public_gym_class_booking(booking_id):
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return build_error_response('Usuario no encontrado', 404, 'not_found')

    booking = PublicClassBooking.query.filter_by(id=booking_id, client_email=user.email).first()
    session = None
    if booking and booking.session_id:
        session = lock_for_booking(ClassSession, booking.session_id)
        booking = PublicClassBooking.query.filter_by(id=booking_id, client_email=user.email).populate_existing().first()
    if not booking:
        return build_error_response('Reserva no encontrada', 404, 'not_found')
    return _cancel_own_booking(user, booking, session, 'public_class_booking_cancelled')


# --- Asistente del panel (lenguaje natural) ---
# El modelo solo interpreta. Todo pasa por los endpoints del panel con el token de quien pregunta, así
# el asistente puede exactamente lo mismo que esa persona con los botones (rol, gimnasio y sucursal).

def _assistant_api(method, path, json_body=None, query=None, idempotency_key=None):
    """Llama a un endpoint propio como lo haría el panel. Devuelve (status, payload)."""
    headers = {'Authorization': request.headers.get('Authorization', '')}
    if idempotency_key:
        headers['Idempotency-Key'] = idempotency_key
    response = app.test_client().open(path, method=method, json=json_body, query_string=query, headers=headers)
    return response.status_code, (response.get_json(silent=True) or {})


def _assistant_error_text(payload, fallback='No se pudo completar'):
    return payload.get('error') or payload.get('message') or fallback


def _member_label(member):
    name = f"{member.get('name') or ''} {member.get('last_name') or ''}".strip()
    return f"{name} (DNI {member['dni']})" if member.get('dni') else name


def _assistant_member(member_id):
    if member_id is None:
        return None, 'Falta el alumno: buscalo primero.'
    status, payload = _assistant_api('GET', f'/api/v1/admin/members/{member_id}')
    if status != 200:
        return None, 'No encontré ese alumno en el estudio.'
    return payload['member'], None


def _assistant_session(user, session_id):
    gym_settings = get_gym_settings_for_user(user)
    session = db.session.get(ClassSession, session_id) if session_id is not None else None
    if (not session or session.gym_settings_id != gym_settings.id or session.is_active is False
            or not staff_sees_branch(user, gym_settings, session.branch_id)):
        return None, 'No encontré esa clase: buscala con ver_clases.'
    return session, None


def _session_label(session):
    branch = db.session.get(Branch, session.branch_id) if session.branch_id else None
    extra = ', '.join(part for part in (branch.name if branch else None, session.instructor) if part)
    label = f"{session.class_type} del {assistant_rules.format_class_time(session.starts_at)}"
    return f"{label} ({extra})" if extra else label


def _assistant_read(user, name, args):
    """Ejecuta una consulta y devuelve datos compactos para el modelo."""
    if name == 'buscar_alumnos':
        status, payload = _assistant_api('GET', '/api/admin/users')
        if status != 200:
            return {'error': _assistant_error_text(payload)}
        members = [u for u in payload.get('users', []) if u.get('role') == 'cliente']
        found = assistant_rules.search_members(str(args.get('texto') or ''), members)
        return {'alumnos': [{
            'id': m['id'], 'nombre': f"{m['name']} {m.get('last_name') or ''}".strip(), 'dni': m.get('dni'),
            'telefono': m.get('phone'), 'sucursal': m.get('branch_name'), 'abono': m.get('plan'),
            'estado': m.get('plan_status'), 'clases_restantes': m.get('class_credits'),
            'vence': m.get('class_credits_until'),
        } for m in found], 'total_encontrados': len(found)}

    if name == 'ver_alumno':
        member, error = _assistant_member(assistant_rules.int_arg(args, 'alumno_id'))
        if error:
            return {'error': error}
        keep = ('id', 'name', 'last_name', 'dni', 'phone', 'email', 'branch_id', 'plan', 'plan_status',
                'plan_end_date', 'class_credits', 'class_credits_total', 'classes_unlimited',
                'medical_certificate_status', 'notes', 'current_contract', 'upcoming_contracts')
        data = {key: member.get(key) for key in keep}
        data['ultimos_cobros'] = [{k: p.get(k) for k in ('amount', 'method', 'paid_on', 'description',
                                                          'contract_name', 'voided')}
                                  for p in member.get('payments', [])[:5]]
        return data

    if name == 'listar_abonos':
        status, payload = _assistant_api('GET', '/api/v1/admin/membership-types')
        if status != 200:
            return {'error': _assistant_error_text(payload)}
        return {'abonos': [{k: t.get(k) for k in ('id', 'name', 'price', 'class_credits', 'duration_unit',
                                                   'duration_count', 'is_active')}
                           for t in payload.get('membership_types', [])]}

    if name == 'ver_clases':
        status, payload = _assistant_api('GET', '/api/v1/admin/class-sessions', query={'date': args.get('fecha')})
        if status != 200:
            return {'error': _assistant_error_text(payload)}
        branch_filter = assistant_rules.normalize(args.get('sucursal'))
        sessions = []
        for item in payload.get('sessions', []):
            if branch_filter and branch_filter not in assistant_rules.normalize(item.get('branch_name')):
                continue
            sessions.append({
                'id': item['id'], 'hora': item['starts_at'][11:16], 'clase': item['class_type'],
                'sucursal': item.get('branch_name'), 'profesor': item.get('instructor'),
                'cupo': item['capacity'], 'libres': max(item['capacity'] - len(item['bookings']), 0),
                'anotados': [b['name'] for b in item['bookings']],
                'lista_de_espera': [b['name'] for b in item['waitlist']], 'ya_empezo': item['started'],
            })
        return {'fecha': payload.get('date'), 'clases': sessions}

    if name == 'ver_caja':
        status, payload = _assistant_api('GET', '/api/v1/admin/cash', query={'date': args.get('fecha')})
        if status != 200:
            return {'error': _assistant_error_text(payload)}
        return {'fecha': payload.get('date'), 'resumen': payload.get('summary'),
                'cerrada': bool(payload.get('closure')),
                'movimientos': [{k: m.get(k) for k in ('kind', 'method', 'amount', 'member_name', 'description',
                                                        'contract_name', 'voided')}
                                for m in payload.get('movements', [])]}

    if name == 'ver_vencimientos':
        days = assistant_rules.int_arg(args, 'dias')
        status, payload = _assistant_api('GET', '/api/v1/admin/members/expiring',
                                         query={'days': 7 if days is None else days})
        if status != 200:
            return {'error': _assistant_error_text(payload)}
        return {'hoy': payload.get('today'), 'alumnos': [{
            'id': m['id'], 'nombre': f"{m['name']} {m.get('last_name') or ''}".strip(), 'telefono': m.get('phone'),
            'abono': m.get('plan'), 'vence': m.get('plan_end_date'), 'dias': m.get('days_left'),
            'saldo': m.get('balance'), 'sucursal': m.get('branch_name'),
        } for m in payload.get('members', [])]}

    return {'error': 'Herramienta desconocida'}


def _assistant_prepare(user, name, args):
    """Valida una acción y arma (resumen, pedido al endpoint) sin ejecutarla. Devuelve (None, None, error) si no se puede."""
    today = local_now().date()
    int_arg = assistant_rules.int_arg

    if name == 'alta_alumno':
        fields = {'name': args.get('nombre'), 'last_name': args.get('apellido'), 'dni': args.get('dni'),
                  'phone': args.get('telefono'), 'email': args.get('email')}
        fields = {k: (str(v).strip() if v is not None else None) for k, v in fields.items()}
        fields = {k: v for k, v in fields.items() if v}
        profile, errors = validate_member_update(fields)
        gym_settings = get_gym_settings_for_user(user)
        branch_id = int_arg(args, 'sucursal_id') or staff_branch_id(user, gym_settings)
        resolved, branch_error = resolve_branch_id(gym_settings.id, branch_id)
        if branch_error:
            errors['branch_id'] = branch_error + ' (preguntá en qué sucursal entrena)'
        if profile.get('dni') and User.query.filter_by(gym_settings_id=gym_settings.id, dni=profile['dni']).first():
            errors['dni'] = 'Ya hay un alumno con ese DNI: buscalo en vez de darlo de alta.'
        if errors:
            return None, None, ' '.join(errors.values())
        branch = db.session.get(Branch, resolved) if resolved else None
        details = [f"DNI {profile['dni']}" if profile.get('dni') else None,
                   f"tel. {profile['phone']}" if profile.get('phone') else None,
                   profile.get('email'), f"sucursal {branch.name}" if branch else None]
        summary = f"Dar de alta a {profile['name']} {profile.get('last_name') or ''}".strip()
        detail_text = ', '.join(d for d in details if d)
        summary += f" ({detail_text})" if detail_text else ''
        body = {**{k: v for k, v in profile.items() if v}, 'branch_id': resolved}
        return summary, {'method': 'POST', 'path': '/api/v1/admin/users', 'json': body}, None

    member, error = _assistant_member(int_arg(args, 'alumno_id'))
    if error:
        return None, None, error
    who = _member_label(member)

    if name == 'registrar_cobro':
        values, errors = validate_payment({'kind': 'payment', 'method': args.get('medio'),
                                           'amount': args.get('monto'), 'description': args.get('concepto')}, today)
        if errors:
            return None, None, ' '.join(errors.values())
        contracts = ([member['current_contract']] if member.get('current_contract') else []) + member.get('upcoming_contracts', [])
        contract_id = int_arg(args, 'contrato_id')
        contract = next((c for c in contracts if c['id'] == contract_id), None)
        if contract_id is not None and not contract:
            return None, None, 'Ese abono no es del alumno: revisá la ficha con ver_alumno.'
        if not contract and not values['description'] and contracts:
            contract = contracts[0]  # Sin concepto, lo que se paga es el abono vigente.
        if not contract and not values['description']:
            return None, None, 'El alumno no tiene abono: preguntá qué paga (concepto) o asignale un abono con el cobro.'
        what = f"abono {contract['name']}" if contract else values['description']
        summary = (f"Registrar un cobro de {assistant_rules.format_money(values['amount'])} en "
                   f"{assistant_rules.METHOD_LABELS[values['method']]} a {who}, por {what}")
        if contract and contract.get('balance') is not None:
            summary += f" (saldo antes del cobro: {assistant_rules.format_money(contract['balance'])})"
        body = {'kind': 'payment', 'member_id': member['id'], 'amount': str(values['amount']),
                'method': values['method'], 'description': values['description'],
                'contract_id': contract['id'] if contract else None}
        return summary, {'method': 'POST', 'path': '/api/v1/admin/payments', 'json': body}, None

    if name == 'asignar_abono':
        membership_type = db.session.get(MembershipType, int_arg(args, 'abono_id') or 0)
        if not membership_type or membership_type.gym_settings_id != get_gym_settings_for_user(user).id:
            return None, None, 'No encontré ese abono: usá listar_abonos.'
        if not membership_type.is_active:
            return None, None, 'Ese abono está desactivado.'
        start, start_error = parse_start_date(args.get('fecha_inicio'), today)
        if start_error:
            return None, None, start_error
        end = period_end(start, membership_type.duration_unit, membership_type.duration_count)
        body = {'membership_type_id': membership_type.id, 'start_date': start.isoformat()}
        summary = (f"Asignar el abono {membership_type.name} ({assistant_rules.format_money(membership_type.price)}) "
                   f"a {who}, del {assistant_rules.format_day(start)} al {assistant_rules.format_day(end)}")
        if args.get('cobro_monto') not in (None, '', 0):
            values, errors = validate_payment({'kind': 'payment', 'method': args.get('cobro_medio'),
                                               'amount': args.get('cobro_monto')}, today)
            if errors:
                return None, None, ' '.join(errors.values())
            body['payment'] = {'amount': str(values['amount']), 'method': values['method']}
            summary += (f", cobrando {assistant_rules.format_money(values['amount'])} en "
                        f"{assistant_rules.METHOD_LABELS[values['method']]}")
        else:
            summary += ', sin cobro por ahora'
        return summary, {'method': 'POST', 'path': f"/api/v1/admin/members/{member['id']}/membership", 'json': body}, None

    if name in ('anotar_en_clase', 'sacar_de_clase'):
        session, error = _assistant_session(user, int_arg(args, 'clase_id'))
        if error:
            return None, None, error
        label = _session_label(session)
        member_user = db.session.get(User, member['id'])
        booking = find_session_booking(session.id, member_user)
        if name == 'anotar_en_clase':
            if booking:
                return None, None, 'Ya está anotado en esa clase.'
            if session.starts_at.date() < today:
                return None, None, 'Esa clase es de un día anterior.'
            reason = get_branch_error(member_user, session) or get_booking_error(member_user, session.starts_at.date())
            if reason:
                return None, None, f'No se puede anotar: «{reason}». Si corresponde, primero asignale o renovale el abono.'
            full = confirmed_bookings_count(session.id) >= session.capacity
            summary = f"Anotar a {who} en {label}"
            if full:
                summary += ' (la clase está completa: queda en lista de espera)'
            return summary, {'method': 'POST', 'path': f'/api/v1/admin/class-sessions/{session.id}/bookings',
                             'json': {'member_id': member['id']}}, None
        if not booking:
            return None, None, 'No está anotado en esa clase.'
        refund = bool(args.get('devolver_clase'))
        kind = 'member' if isinstance(booking, ClassBooking) else 'public'
        summary = f"Sacar a {who} de {label}, {'devolviéndole' if refund else 'sin devolverle'} la clase"
        return summary, {'method': 'DELETE',
                         'path': f'/api/v1/admin/class-sessions/{session.id}/bookings/{kind}/{booking.id}',
                         'query': {'refund': 'true' if refund else 'false'}}, None

    return None, None, 'Herramienta desconocida'


@app.route('/api/v1/admin/assistant/chat', methods=['POST'])
@jwt_required()
def assistant_chat():
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    api_key = os.getenv('DEEPSEEK_API_KEY')
    if not api_key:
        return build_error_response('El asistente todavía no está configurado en el servidor', 503,
                                    'assistant_not_configured')
    history, error = assistant_rules.clean_history((request.get_json(silent=True) or {}).get('messages'))
    if error:
        return build_error_response(error, 400, 'validation_error')

    gym_settings = get_gym_settings_for_user(user)
    limit = staff_branch_id(user, gym_settings)
    messages = [{'role': 'system', 'content': assistant_rules.system_prompt(
        assistant_name=ASSISTANT_NAME, gym_name=gym_settings.gym_name or 'el estudio',
        user_name=user.name, role=user.role, now=local_now(),
        branches=[{'id': b.id, 'name': b.name} for b in active_branches(gym_settings.id)],
        staff_branch=db.session.get(Branch, limit).name if limit else None)}] + history

    proposals, reply, corrected = [], None, False
    try:
        for _round in range(assistant_rules.MAX_TOOL_ROUNDS):
            message = assistant_rules.chat_completion(
                messages, api_key=api_key, base_url=os.getenv('DEEPSEEK_BASE_URL', assistant_rules.DEFAULT_BASE_URL),
                model=os.getenv('ASSISTANT_MODEL', assistant_rules.DEFAULT_MODEL))
            calls = message.get('tool_calls') or []
            messages.append({key: message[key] for key in ('role', 'content', 'tool_calls', 'reasoning_content')
                             if message.get(key) is not None})
            if not calls:
                reply = (message.get('content') or '').strip()
                # Dijo que dejó algo para confirmar sin haberlo armado: se le pide una vez que lo corrija.
                if not proposals and not corrected and assistant_rules.claims_pending(reply):
                    corrected, reply = True, None
                    messages.append({'role': 'user', 'content': assistant_rules.PENDING_CORRECTION})
                    continue
                break
            for call in calls:
                name = (call.get('function') or {}).get('name')
                args = assistant_rules.parse_arguments((call.get('function') or {}).get('arguments'))
                if name in assistant_rules.READ_TOOL_NAMES:
                    result = _assistant_read(user, name, args)
                elif name in assistant_rules.WRITE_TOOL_NAMES:
                    summary, spec, prep_error = _assistant_prepare(user, name, args)
                    if prep_error:
                        result = {'error': prep_error}
                    else:
                        action = AssistantAction(id=str(uuid.uuid4()), user_id=user.id, gym_settings_id=gym_settings.id,
                                                 tool=name, summary=summary, request_json=json.dumps(spec))
                        db.session.add(action)
                        db.session.commit()
                        proposals.append({'id': action.id, 'tool': name, 'summary': summary})
                        result = {'estado': 'pendiente de confirmación (todavía no se hizo)', 'resumen': summary}
                else:
                    result = {'error': 'Herramienta desconocida'}
                messages.append({'role': 'tool', 'tool_call_id': call.get('id'),
                                 'content': assistant_rules.truncate_result(result)})
    except assistant_rules.AssistantError as llm_error:
        logger.warning('assistant_llm_error user=%s error=%s', user.id, llm_error)
        if not proposals:
            return build_error_response('El asistente no está respondiendo. Probá de nuevo en un rato.', 502,
                                        'assistant_unavailable')
    if not reply:
        reply = 'Revisá lo que preparé y confirmalo.' if proposals else 'No pude resolverlo. ¿Me lo pedís de otra forma?'
    return jsonify({'success': True, 'reply': reply, 'proposals': proposals})


def _assistant_action_for(user, action_id):
    action = (AssistantAction.query.filter_by(id=action_id, user_id=user.id)
              .with_for_update().populate_existing().first())
    if not action:
        return None, build_error_response('Acción no encontrada', 404, 'not_found')
    if action.status != 'pending':
        return None, build_error_response('Esta acción ya fue confirmada o cancelada', 409, 'conflict')
    if action.created_at < datetime.utcnow() - timedelta(minutes=assistant_rules.ACTION_TTL_MINUTES):
        action.status = 'cancelled'
        action.decided_at = datetime.utcnow()
        db.session.commit()
        return None, build_error_response('Pasó mucho tiempo: pedíselo de nuevo al asistente', 409, 'expired')
    return action, None


@app.route('/api/v1/admin/assistant/actions/<action_id>/confirm', methods=['POST'])
@jwt_required()
def confirm_assistant_action(action_id):
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    action, error = _assistant_action_for(user, action_id)
    if error:
        return error
    # Se marca antes de ejecutar: un doble clic encuentra la acción en curso y no la repite.
    action.status = 'running'
    action.decided_at = datetime.utcnow()
    db.session.commit()

    spec = json.loads(action.request_json)
    try:
        status, payload = _assistant_api(spec['method'], spec['path'], json_body=spec.get('json'),
                                         query=spec.get('query'), idempotency_key=f'assistant-{action.id}')
    except Exception:  # noqa: BLE001 - la acción no puede quedar trabada "en curso"
        logger.exception('assistant_action_failed action=%s', action_id)
        db.session.rollback()
        status, payload = 500, {'error': 'No se pudo completar. Revisalo desde la sección correspondiente.'}
    action = db.session.get(AssistantAction, action_id)
    ok = 200 <= status < 300
    action.status = 'done' if ok else 'failed'
    message = f'Listo: {assistant_rules.done_text(action.summary)}.' if ok else _assistant_error_text(payload)
    if ok and action.tool == 'anotar_en_clase' and (payload.get('booking') or {}).get('status') == 'waitlist':
        message += ' Quedó en lista de espera porque la clase está completa.'
    if ok and action.tool == 'alta_alumno':
        message += ' Ya podés pedirme asignarle un abono o anotarlo en una clase.'
    action.result = message
    create_audit_log('assistant_action_confirmed', 'assistant_action', actor_user_id=user.id,
                     detail=f'action_id={action.id};tool={action.tool};status={action.status};http={status}')
    db.session.commit()
    return jsonify({'success': ok, 'status': action.status, 'message': message}), (200 if ok else 400)


@app.route('/api/v1/admin/assistant/actions/<action_id>/cancel', methods=['POST'])
@jwt_required()
def cancel_assistant_action(action_id):
    user, forbidden = require_admin_or_403(allow_staff=True)
    if forbidden:
        return forbidden
    action, error = _assistant_action_for(user, action_id)
    if error:
        return error
    action.status = 'cancelled'
    action.decided_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'status': 'cancelled', 'message': 'Cancelado, no se hizo nada.'})


@app.route('/<subdomain>', methods=['GET'])
def public_booking_page(subdomain):
    settings = GymSettings.query.filter_by(gym_subdomain=subdomain).first()
    if not settings:
        return 'Gimnasio no encontrado', 404
    
    return jsonify({
        'gym_name': settings.gym_name,
        'address': settings.address,
        'phone': settings.phone,
        'email': settings.email,
        'logo_url': settings.logo_url,
        'primary_color': settings.primary_color,
        'secondary_color': settings.secondary_color
    })


@app.route('/api/gym/logo', methods=['POST'])
@jwt_required()
def upload_logo():
    user, forbidden = require_admin_or_403(require_gym=False)
    if forbidden:
        return forbidden
    user_id = user.id
    
    if 'file' not in request.files:
        return jsonify({'error': 'No se encontró archivo'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No se seleccionó archivo'}), 400
    
    if file and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f"logo_{user_id}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}.{ext}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        logo_url = f"/uploads/{filename}"
        
        settings = get_gym_settings_for_user(db.session.get(User, user_id))
        if settings:
            settings.logo_url = logo_url
            settings.updated_at = datetime.utcnow()
            db.session.commit()
        
        return jsonify({'success': True, 'logo_url': logo_url})
    
    return jsonify({'error': 'Tipo de archivo no permitido'}), 400


@app.route('/api/uploads/<filename>')
def api_uploads(filename):
    from flask import send_from_directory
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    from flask import send_from_directory
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/api/gym/public/<subdomain>', methods=['GET'])
def get_public_gym_settings(subdomain):
    settings = GymSettings.query.filter_by(gym_subdomain=subdomain).first()
    if not settings:
        return jsonify({'error': 'Gimnasio no encontrado'}), 404
    
    return jsonify({
        'gym_name': settings.gym_name or '',
        'gym_subdomain': settings.gym_subdomain or '',
        'address': settings.address or '',
        'phone': settings.phone or '',
        'email': settings.email or '',
        'logo_url': settings.logo_url or '',
        'primary_color': settings.primary_color or '#1a5f66',
        'secondary_color': settings.secondary_color or '#e68a00',
        'cancel_without_penalty_hours': max(int(settings.cancel_without_penalty_hours or 0), 0),
        'branches': [{'name': b.name, 'address': b.address or ''} for b in active_branches(settings.id)],
        'membership_types': _public_membership_types(settings.id),
        'instructors': [{'name': i.name, 'specialties': list(i.specialties or []), 'bio': i.bio or ''}
                        for i in Instructor.query.filter_by(gym_settings_id=settings.id, is_active=True)
                        .order_by(Instructor.name)],
    })


def _public_membership_types(gym_settings_id):
    """Abonos activos para la página pública, con el más elegido marcado (sin mostrar cuántos alumnos tiene)."""
    types = (MembershipType.query.filter_by(gym_settings_id=gym_settings_id, is_active=True)
             .order_by(MembershipType.price.asc(), MembershipType.name.asc()).all())
    counts = dict(db.session.query(User.membership_type_id, db.func.count(User.id))
                  .filter(User.gym_settings_id == gym_settings_id, User.membership_type_id.in_([t.id for t in types]),
                          User.plan_status == 'active')
                  .group_by(User.membership_type_id).all()) if types else {}
    popular = max(counts, key=counts.get) if counts else None
    return [{
        'name': t.name, 'description': t.description or '', 'price': float(t.price or 0),
        'duration_unit': t.duration_unit, 'duration_count': t.duration_count, 'class_credits': t.class_credits,
        'popular': t.id == popular,
    } for t in types]


@app.route('/api/gym/public/<subdomain>/manifest.webmanifest', methods=['GET'])
def get_gym_web_manifest(subdomain):
    """Manifest para instalar la página de reservas del gimnasio como app en el celular."""
    settings = GymSettings.query.filter_by(gym_subdomain=subdomain).first()
    if not settings:
        return jsonify({'error': 'Gimnasio no encontrado'}), 404
    response = jsonify(build_web_manifest(settings.gym_name, settings.gym_subdomain, settings.primary_color))
    response.headers['Content-Type'] = 'application/manifest+json'
    response.headers['Cache-Control'] = 'public, max-age=3600'
    return response


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('DEBUG', 'false').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)
