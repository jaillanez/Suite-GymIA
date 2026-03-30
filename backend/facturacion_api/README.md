# GymIA Facturación - Backend API

## Setup

```bash
cd ~/Projects/gymia.facturacion/api
cp .env.example .env
```

Edita `.env` con tus credenciales de Mercado Pago:
- `MP_ACCESS_TOKEN` - Tu Access Token de Mercado Pago
- `MP_PUBLIC_KEY` - Tu Public Key de Mercado Pago

```bash
pip install -r requirements.txt
python app.py
```

## API Endpoints

### Health Check
```
GET /api/health
```

### Planes
```
GET /api/plans
```

### Facturas
```
GET /api/invoices
GET /api/invoices/:id
```

### Suscripciones
```
GET /api/subscriptions
GET /api/subscriptions/:id
POST /api/cancel-subscription
POST /api/renew-subscription
```

### Pagos
```
POST /api/create-preference
POST /api/create-card-token
POST /api/process-payment
GET /api/payment/:id
```

### Webhooks
```
POST /api/webhook/mercadopago
```

## Configurar Webhook en Mercado Pago

1. Ve a https://www.mercadopago.com.ar/developers/panel
2. Selecciona tu aplicación
3. En "Webhooks", agrega la URL:
   ```
   https://tu-dominio.com/api/webhook/mercadopago
   ```

## Ejecutar con ngrok (desarrollo)

```bash
ngrok http 5000
```

Copia la URL de ngrok y ponla en el campo `webhook_url` al crear preferencias.
