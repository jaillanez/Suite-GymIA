import os
import uuid
import logging
from flask import Flask, request, jsonify, g
from flask_cors import CORS
from dotenv import load_dotenv
import mercadopago
from datetime import datetime
from werkzeug.exceptions import HTTPException

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('gymia.facturacion_api')

mp = mercadopago.SDK(os.getenv('MP_ACCESS_TOKEN'))
IDEMPOTENCY_CACHE = {}

PLANS = {
    'mensual': {'name': 'Plan Mensual', 'price': 5000, 'interval': 'month'},
    'trimestral': {'name': 'Plan Trimestral', 'price': 13500, 'interval': '3 months'},
    'anual': {'name': 'Plan Anual', 'price': 45000, 'interval': 'year'},
}

invoices_db = [
    {
        'id': 'FAC-2026-001',
        'date': '2026-03-24',
        'description': f"Plan Anual {os.getenv('BRAND_NAME', 'Alma')}",
        'amount': 12000,
        'status': 'paid',
        'payment_method': 'mercadopago',
        'transaction_id': 'MP-1234567890'
    }
]

subscriptions_db = [
    {
        'id': 'SUB-001',
        'user_id': 'USR-123',
        'plan': 'anual',
        'status': 'active',
        'start_date': '2025-12-15',
        'end_date': '2026-12-15',
        'next_billing': '2026-12-15'
    }
]


def build_error_response(message, status_code=400, code='bad_request'):
    payload = {
        'success': False,
        'error': message,
        'code': code,
        'correlation_id': getattr(g, 'correlation_id', None)
    }
    return jsonify(payload), status_code


def replay_idempotent_response(endpoint):
    idempotency_key = request.headers.get('Idempotency-Key')
    if not idempotency_key:
        return None, None

    cache_key = f"{endpoint}:{idempotency_key}"
    cached = IDEMPOTENCY_CACHE.get(cache_key)
    if not cached:
        return None, idempotency_key

    payload = dict(cached['payload'])
    payload['idempotent_replay'] = True
    return (jsonify(payload), cached['status_code']), idempotency_key


def store_idempotent_response(endpoint, idempotency_key, payload, status_code):
    if not idempotency_key:
        return

    cache_key = f"{endpoint}:{idempotency_key}"
    IDEMPOTENCY_CACHE[cache_key] = {
        'payload': payload,
        'status_code': status_code,
        'created_at': datetime.now().isoformat(),
    }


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
    logger.exception('Unhandled error in billing API [%s]', getattr(g, 'correlation_id', 'no-correlation-id'))
    if request.path.startswith('/api/'):
        return build_error_response('Error interno del servidor', 500, 'internal_error')
    raise error


@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'correlation_id': getattr(g, 'correlation_id', None)
    })


@app.route('/api/v1/health', methods=['GET'])
def health_check_v1():
    return health_check()


@app.route('/api/plans', methods=['GET'])
def get_plans():
    return jsonify({'plans': PLANS})


@app.route('/api/invoices', methods=['GET'])
def get_invoices():
    user_id = request.args.get('user_id')
    if user_id:
        user_invoices = [inv for inv in invoices_db if inv.get('user_id') == user_id]
        return jsonify({'invoices': user_invoices})
    return jsonify({'invoices': invoices_db})


@app.route('/api/invoices/<invoice_id>', methods=['GET'])
def get_invoice(invoice_id):
    invoice = next((inv for inv in invoices_db if inv['id'] == invoice_id), None)
    if invoice:
        return jsonify(invoice)
    return jsonify({'error': 'Invoice not found'}), 404


@app.route('/api/subscriptions', methods=['GET'])
def get_subscriptions():
    user_id = request.args.get('user_id')
    if user_id:
        user_subs = [sub for sub in subscriptions_db if sub['user_id'] == user_id]
        return jsonify({'subscriptions': user_subs})
    return jsonify({'subscriptions': subscriptions_db})


@app.route('/api/subscriptions/<sub_id>', methods=['GET'])
def get_subscription(sub_id):
    subscription = next((sub for sub in subscriptions_db if sub['id'] == sub_id), None)
    if subscription:
        return jsonify(subscription)
    return jsonify({'error': 'Subscription not found'}), 404


@app.route('/api/create-preference', methods=['POST'])
def create_preference():
    try:
        replay, idempotency_key = replay_idempotent_response('/api/create-preference')
        if replay:
            return replay

        data = request.json
        plan_id = data.get('plan_id', 'anual')
        user_email = data.get('email', '')
        user_id = data.get('user_id', '')

        if plan_id not in PLANS:
            return jsonify({'error': 'Plan not found'}), 400

        plan = PLANS[plan_id]

        preference_data = {
            'items': [
                {
                    'title': plan['name'],
                    'quantity': 1,
                    'currency_id': 'ARS',
                    'unit_price': float(plan['price'])
                }
            ],
            'payer': {
                'email': user_email
            },
            'back_urls': {
                'success': f'{data.get("success_url", "http://localhost:8000")}/payment-success.html',
                'failure': f'{data.get("failure_url", "http://localhost:8000")}/index.html',
                'pending': f'{data.get("pending_url", "http://localhost:8000")}/index.html'
            },
            'external_reference': user_id,
            'notification_url': data.get('webhook_url', 'http://localhost:5000/api/webhook/mercadopago'),
            'auto_return': 'approved'
        }

        result = mp.preference().create(preference_data)

        if result['status'] == 201:
            payload = {
                'success': True,
                'preference_id': result['response']['id'],
                'init_point': result['response']['init_point'],
                'sandbox_init_point': result['response'].get('sandbox_init_point')
            }
            store_idempotent_response('/api/create-preference', idempotency_key, payload, 200)
            return jsonify(payload)
        else:
            return jsonify({'error': 'Failed to create preference', 'details': result}), 500

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/create-card-token', methods=['POST'])
def create_card_token():
    try:
        data = request.json
        card_data = {
            'card_number': data.get('card_number', '').replace(' ', ''),
            'security_code': data.get('cvv', ''),
            'expiration_month': data.get('expiration_month', ''),
            'expiration_year': data.get('expiration_year', ''),
            'cardholder': {
                'name': data.get('cardholder_name', ''),
                'identification': {
                    'type': data.get('doc_type', 'DNI'),
                    'number': data.get('doc_number', '')
                }
            }
        }

        result = mp.card_token().create(card_data)

        if result['status'] == 201:
            return jsonify({
                'success': True,
                'token': result['response']['id']
            })
        else:
            return jsonify({'error': 'Failed to create card token', 'details': result}), 500

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/process-payment', methods=['POST'])
def process_payment():
    try:
        replay, idempotency_key = replay_idempotent_response('/api/process-payment')
        if replay:
            return replay

        data = request.json
        token = data.get('token')
        plan_id = data.get('plan_id', 'anual')
        user_email = data.get('email', '')
        user_id = data.get('user_id', '')

        if plan_id not in PLANS:
            return jsonify({'error': 'Plan not found'}), 400

        plan = PLANS[plan_id]

        payment_data = {
            'transaction_amount': float(plan['price']),
            'token': token,
            'description': plan['name'],
            'installments': int(data.get('installments', 1)),
            'payment_method_id': data.get('payment_method_id'),
            'payer': {
                'email': user_email,
                'identification': {
                    'type': data.get('doc_type', 'DNI'),
                    'number': data.get('doc_number', '')
                }
            },
            'external_reference': user_id
        }

        result = mp.payment().create(payment_data)

        if result['status'] == 201:
            payment = result['response']
            
            invoice = {
                'id': f'FAC-{datetime.now().year}-{len(invoices_db) + 1:03d}',
                'date': datetime.now().strftime('%Y-%m-%d'),
                'description': plan['name'],
                'amount': plan['price'],
                'status': 'paid' if payment['status'] == 'approved' else 'pending',
                'payment_method': payment.get('payment_type_id', 'card'),
                'transaction_id': str(payment['id']),
                'user_id': user_id
            }
            invoices_db.append(invoice)

            payload = {
                'success': True,
                'payment_id': payment['id'],
                'status': payment['status'],
                'invoice': invoice
            }
            store_idempotent_response('/api/process-payment', idempotency_key, payload, 200)
            return jsonify(payload)
        else:
            return jsonify({'error': 'Payment failed', 'details': result}), 500

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/webhook/mercadopago', methods=['POST'])
def webhook_mercadopago():
    try:
        if request.json:
            payment_id = request.json.get('data', {}).get('id')
            topic = request.args.get('topic', request.json.get('type'))

            if topic == 'payment' and payment_id:
                payment_info = mp.payment().get(payment_id)
                
                if payment_info['status'] == 200:
                    payment = payment_info['response']
                    user_id = payment.get('external_reference')
                    status = payment['status']

                    invoice = next(
                        (inv for inv in invoices_db if inv.get('transaction_id') == str(payment_id)),
                        None
                    )

                    if invoice:
                        invoice['status'] = 'paid' if status == 'approved' else status

                    print(f'Payment {payment_id} updated to status: {status}')

            return jsonify({'received': True})

    except Exception as e:
        print(f'Webhook error: {str(e)}')
        return jsonify({'error': str(e)}), 500

    return jsonify({'received': True})


@app.route('/api/payment/<payment_id>', methods=['GET'])
def get_payment(payment_id):
    try:
        result = mp.payment().get(payment_id)
        if result['status'] == 200:
            return jsonify(result['response'])
        return jsonify({'error': 'Payment not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/cancel-subscription', methods=['POST'])
def cancel_subscription():
    try:
        data = request.json
        sub_id = data.get('subscription_id')

        subscription = next((sub for sub in subscriptions_db if sub['id'] == sub_id), None)
        
        if subscription:
            subscription['status'] = 'cancelled'
            subscription['cancelled_at'] = datetime.now().isoformat()
            return jsonify({'success': True, 'subscription': subscription})
        
        return jsonify({'error': 'Subscription not found'}), 404

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/renew-subscription', methods=['POST'])
def renew_subscription():
    try:
        data = request.json
        sub_id = data.get('subscription_id')
        plan_id = data.get('plan_id', 'anual')

        if plan_id not in PLANS:
            return jsonify({'error': 'Plan not found'}), 400

        plan = PLANS[plan_id]
        
        preference_data = {
            'items': [
                {
                    'title': f'Renuevo - {plan["name"]}',
                    'quantity': 1,
                    'currency_id': 'ARS',
                    'unit_price': float(plan['price'])
                }
            ],
            'back_urls': {
                'success': f'{data.get("success_url", "http://localhost:8000")}/payment-success.html',
                'failure': f'{data.get("failure_url", "http://localhost:8000")}/index.html'
            },
            'auto_return': 'approved'
        }

        result = mp.preference().create(preference_data)

        if result['status'] == 201:
            return jsonify({
                'success': True,
                'init_point': result['response']['init_point']
            })
        
        return jsonify({'error': 'Failed to create renewal preference'}), 500

    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('DEBUG', 'false').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)
