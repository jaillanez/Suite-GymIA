# GymIA - Sistema de Gestión de Gimnasios

Sistema completo de gestión de gimnasios con soporte multi-tenant, chat IA, y reservas públicas.

## Estructura del Proyecto

```
GymIA/
├── api/                    # API principal (desarrollo)
├── docker/
│   ├── main_api/          # API Flask para producción
│   ├── facturacion_api/  # API de facturación
│   ├── html/              # Frontend HTML
│   ├── nginx/             # Configuración nginx
│   └── docker-compose.yml # Orquestación Docker
└── docs/                  # Documentación
```

## Requisitos

- Docker y Docker Compose
- PostgreSQL 16
- Python 3.11+
- API Keys:
  - Google Gemini AI
  - Mercado Pago

## Instalación

### 1. Clonar repositorio
```bash
git clone https://github.com/Excelencia-Digital-Soft/Suite-GymIA.git
cd Suite-GymIA/docker
```

### 2. Configurar variables de entorno
```bash
cp .env.example .env
# Editar .env con las credenciales
```

### 3. Variables de entorno necesarias
```env
DB_PASSWORD=gymia_secure_password_2024
SECRET_KEY=tu-secret-key-aqui
JWT_SECRET_KEY=tu-jwt-secret-aqui
GEMINI_API_KEY=tu-api-key-de-gemini
MP_ACCESS_TOKEN=tu-token-de-mercadopago
MP_PUBLIC_KEY=tu-public-key-de-mercadopago
```

### 4. Iniciar servicios
```bash
docker compose up -d
```

## Endpoints de la API

### Autenticación
- `POST /api/auth/register` - Registrar usuario
- `POST /api/auth/login` - Iniciar sesión
- `GET /api/auth/me` - Obtener usuario actual

### Gimnasio
- `GET /api/gym/settings` - Obtener configuración (requiere auth)
- `PUT /api/gym/settings` - Actualizar configuración (admin)
- `POST /api/gym/logo` - Subir logo del gimnasio
- `GET /api/gym/public/<subdominio>` - Configuración pública

### Routines y Workouts
- `GET /api/routines` - Listar rutinas
- `POST /api/routines` - Crear rutina
- `PUT /api/routines/<id>` - Actualizar rutina
- `DELETE /api/routines/<id>` - Eliminar rutina

### Progreso
- `GET /api/progress` - Ver progreso
- `POST /api/progress` - Registrar progreso

### Horarios y Reservas
- `GET /api/schedules` - Ver horarios
- `POST /api/schedules` - Reservar clase
- `DELETE /api/schedules/<id>` - Cancelar reserva
- `GET /api/gym/classes` - Ver clases públicas
- `POST /api/gym/classes/book` - Reservar clase pública

### Admin
- `GET /api/admin/users` - Listar usuarios
- `GET /api/admin/dashboard` - Estadísticas
- `GET /api/admin/invoices` - Facturas

### Chat IA
- `POST /api/gymia/chat` - Chat con GymIA (Gemini AI)

## Páginas

- `/` - Login
- `/Menu.html` - Dashboard principal
- `/reservas.html` - Página de reservas pública
- `/<subdominio>` - Página pública del gimnasio

## Base de Datos

### Tablas principales

- `users` - Usuarios del sistema
- `gym_settings` - Configuración por gimnasio
- `routines` - Rutinas de entrenamiento
- `workout_logs` - Registros de entrenamientos
- `progress` - Progreso del usuario
- `schedules` - Reservas de clases
- `invoices` - Facturas
- `access_logs` - Logs de acceso

## Multi-tenant

Cada gimnasio tiene su propia configuración:
- Nombre y branding
- Logo
- Colores personalizados
- Subdominio único

Los admins acceden a su configuración via `admin_id` en `gym_settings`.

## Despliegue

### Producción
```bash
docker compose -f docker-compose.yml up -d --build
```

### Ver logs
```bash
docker compose logs -f api
```

### Reiniciar servicios
```bash
docker compose restart api nginx
```

## Troubleshooting

### Error 500 en login
```bash
docker logs gymia_api
```

### Verificar contenedores
```bash
docker ps
```

### Conectar a la base de datos
```bash
docker exec -it gymia_db psql -U gymia_user -d gymia
```

## Licencia

Propiedad de Excelencia Digital Soft
