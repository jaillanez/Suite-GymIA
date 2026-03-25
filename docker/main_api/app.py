import os
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from dotenv import load_dotenv
from datetime import datetime, timedelta
import mercadopago

load_dotenv()

app = Flask(__name__)

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', 'jwt-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///gymia.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)

CORS(app)
jwt = JWTManager(app)
bcrypt = Bcrypt(app)
db = SQLAlchemy(app)

mp = mercadopago.SDK(os.getenv('MP_ACCESS_TOKEN'))


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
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
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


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


with app.app_context():
    db.create_all()


@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({
        'status': 'healthy',
        'version': '1.0.0',
        'timestamp': datetime.now().isoformat()
    })


@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.json
    
    if User.query.filter_by(email=data.get('email')).first():
        return jsonify({'error': 'El email ya está registrado'}), 400
    
    initials = ''.join([n[0] for n in data.get('name', 'U').split()])[:2].upper()
    
    user = User(
        email=data.get('email'),
        password=bcrypt.generate_password_hash(data.get('password')).decode('utf-8'),
        name=data.get('name'),
        last_name=data.get('last_name'),
        avatar_initials=initials
    )
    
    db.session.add(user)
    db.session.commit()
    
    token = create_access_token(identity=str(user.id))
    
    return jsonify({
        'success': True,
        'token': token,
        'user': {
            'id': user.id,
            'email': user.email,
            'name': user.name,
            'avatar_initials': user.avatar_initials
        }
    }), 201


@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.json
    
    user = User.query.filter_by(email=data.get('email')).first()
    
    if not user or not bcrypt.check_password_hash(user.password, data.get('password', '')):
        return jsonify({'error': 'Credenciales inválidas'}), 401
    
    token = create_access_token(identity=str(user.id))
    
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
            'plan_status': user.plan_status
        }
    })


@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def get_current_user():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    
    if not user:
        return jsonify({'error': 'Usuario no encontrado'}), 404
    
    return jsonify({
        'id': user.id,
        'email': user.email,
        'name': user.name,
        'last_name': user.last_name,
        'avatar_initials': user.avatar_initials,
        'plan': user.plan,
        'plan_status': user.plan_status,
        'plan_end_date': user.plan_end_date.isoformat() if user.plan_end_date else None,
        'current_weight': user.current_weight,
        'target_weight': user.target_weight,
        'height': user.height
    })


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
    if len(month_logs) >= 2 and user.current_weight:
        weight_change = user.current_weight - (month_logs[-1].weight if month_logs else user.current_weight)
    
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
    user_id = int(get_jwt_identity())
    
    schedules = Schedule.query.filter(
        Schedule.user_id == user_id,
        Schedule.date >= datetime.now()
    ).order_by(Schedule.date).all()
    
    return jsonify({
        'schedules': [{
            'id': s.id,
            'class_type': s.class_type,
            'instructor': s.instructor,
            'date': s.date.isoformat() if s.date else None,
            'room': s.room,
            'status': s.status
        } for s in schedules]
    })


@app.route('/api/schedules', methods=['POST'])
@jwt_required()
def book_class():
    user_id = int(get_jwt_identity())
    data = request.json
    
    schedule = Schedule(
        user_id=user_id,
        class_type=data.get('class_type'),
        instructor=data.get('instructor'),
        date=datetime.fromisoformat(data.get('date').replace('Z', '+00:00')),
        room=data.get('room'),
        status='confirmed'
    )
    
    db.session.add(schedule)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'schedule': {
            'id': schedule.id,
            'class_type': schedule.class_type,
            'date': schedule.date.isoformat() if schedule.date else None
        }
    }), 201


@app.route('/api/schedules/<int:schedule_id>', methods=['DELETE'])
@jwt_required()
def cancel_booking(schedule_id):
    user_id = int(get_jwt_identity())
    schedule = Schedule.query.filter_by(id=schedule_id, user_id=user_id).first()
    
    if schedule:
        db.session.delete(schedule)
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'error': 'Reserva no encontrada'}), 404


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
                    'App GymIA básica'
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
                    'App GymIA completa',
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
                    'GymIA con IA avanzada',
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
                'title': f'GymIA - {plan["name"]}',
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
            return jsonify({
                'success': True,
                'preference_id': result['response']['id'],
                'init_point': result['response']['init_point']
            })
        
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
                            description='Membresía GymIA',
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


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('DEBUG', 'false').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)
