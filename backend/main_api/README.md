# GymIA - Backend API

## Setup

```bash
cd ~/Projects/Gymia/backend/main_api
cp .env.example .env
```

Editá `.env` con tus credenciales:

```bash
pip install -r requirements.txt
python app.py
```

## Modelos de Base de Datos

- **User** - Usuarios del sistema
- **Routine** - Rutinas de entrenamiento
- **WorkoutLog** - Registro de entrenamientos
- **Progress** - Seguimiento de progreso
- **Schedule** - Turnos y reservas
- **Invoice** - Facturas y pagos
- **AccessLog** - Control de acceso

## API Endpoints

### Autenticación
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/api/auth/register` | Registrar usuario |
| POST | `/api/auth/login` | Iniciar sesión |
| GET | `/api/auth/me` | Perfil actual (requiere JWT) |

### Dashboard
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/dashboard` | Datos del dashboard |
| GET | `/api/profile` | Ver perfil |
| PUT | `/api/profile` | Actualizar perfil |

### Rutinas
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/routines` | Listar rutinas |
| POST | `/api/routines` | Crear rutina |
| PUT | `/api/routines/:id` | Editar rutina |
| DELETE | `/api/routines/:id` | Eliminar rutina |

### Entrenamientos
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/workouts` | Historial de entrenamientos |
| POST | `/api/workouts` | Registrar entrenamiento |

### Progreso
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/progress` | Ver progreso |
| POST | `/api/progress` | Registrar progreso |

### Turnos
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/schedules` | Listar turnos |
| POST | `/api/schedules` | Reservar clase |
| DELETE | `/api/schedules/:id` | Cancelar reserva |

### Acceso
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/access/qr` | Generar QR de acceso |
| GET | `/api/access/logs` | Historial de accesos |

### Facturación
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/invoices` | Listar facturas |
| GET | `/api/plans` | Ver planes disponibles |
| POST | `/api/create-preference` | Crear preferencia de pago |

### Webhooks
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/api/webhook/mercadopago` | Notificaciones de Mercado Pago |

## Ejemplo de Uso

```bash
# Login
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@test.com","password":"123456"}'

# Obtener dashboard (con token)
curl http://localhost:5000/api/dashboard \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

## Mercado Pago Setup

1. Creá una app en https://www.mercadopago.com.ar/developers/panel
2. Obtené tus credenciales de Sandbox
3. Configurá el webhook con la URL de producción
4. Probá con ngrok en desarrollo:
   ```bash
   ngrok http 5000
   ```
