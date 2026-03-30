# API Documentation

## Base URL
```
Production: http://localhost/api/
Development: http://localhost:5001/api/
```

## Autenticación

Todas las rutas protegidas requieren header:
```
Authorization: Bearer <token>
```

### Register
```
POST /api/auth/register
Content-Type: application/json

Body:
{
  "email": "user@example.com",
  "password": "password123",
  "name": "Usuario",
  "last_name": "Apellido"
}

Response (201):
{
  "success": true,
  "token": "eyJhbGci...",
  "user": {
    "id": 1,
    "email": "user@example.com",
    "name": "Usuario",
    "avatar_initials": "UA"
  }
}
```

### Login
```
POST /api/auth/login
Content-Type: application/json

Body:
{
  "email": "user@example.com",
  "password": "password123"
}

Response (200):
{
  "success": true,
  "token": "eyJhbGci...",
  "user": {...}
}
```

## Gimnasio

### Get Settings (Protegido)
```
GET /api/gym/settings
Authorization: Bearer <token>

Response:
{
  "gym_name": "Mi Gimnasio",
  "gym_subdomain": "migym",
  "address": "Av. Libertador 1234",
  "phone": "+54 11 1234-5678",
  "email": "info@gym.com",
  "logo_url": "/uploads/logo_1_20260326.png",
  "primary_color": "#1a5f66",
  "secondary_color": "#e68a00"
}
```

### Update Settings (Admin)
```
PUT /api/gym/settings
Authorization: Bearer <token>
Content-Type: application/json

Body:
{
  "gym_name": "Nuevo Nombre",
  "gym_subdomain": "nuevogym",
  "address": "Nueva Dirección 456",
  "phone": "+54 11 9876-5432",
  "email": "nuevo@gym.com",
  "logo_url": "/uploads/logo_1_20260326.png",
  "primary_color": "#ff0000",
  "secondary_color": "#00ff00"
}
```

### Upload Logo
```
POST /api/gym/logo
Authorization: Bearer <token>
Content-Type: multipart/form-data

Form Field: file (image)

Response:
{
  "success": true,
  "logo_url": "/uploads/logo_1_20260326.png"
}
```

### Public Settings (Sin Auth)
```
GET /api/gym/public/<subdomain>

Response:
{
  "gym_name": "Mi Gimnasio",
  "gym_subdomain": "migym",
  "address": "Av. Libertador 1234",
  "phone": "+54 11 1234-5678",
  "email": "info@gym.com",
  "logo_url": "/uploads/logo_1_20260326.png",
  "primary_color": "#1a5f66",
  "secondary_color": "#e68a00"
}
```

## Routines

### List
```
GET /api/routines
Authorization: Bearer <token>
```

### Create
```
POST /api/routines
Authorization: Bearer <token>
Content-Type: application/json

Body:
{
  "name": "Rutina Pierna",
  "muscle_group": "pierna",
  "exercises": [
    {"name": "Sentadilla", "sets": 4, "reps": 12},
    {"name": "Prensa", "sets": 3, "reps": 15}
  ]
}
```

## Progress

### List
```
GET /api/progress
Authorization: Bearer <token>
```

### Create Entry
```
POST /api/progress
Authorization: Bearer <token>
Content-Type: application/json

Body:
{
  "date": "2026-03-25",
  "weight": 75.5,
  "body_fat": 18.5,
  "notes": "Buen día de entrenamiento"
}
```

## Chat IA

### Send Message
```
POST /api/gymia/chat
Authorization: Bearer <token>
Content-Type: application/json

Body:
{
  "message": "¿Qué ejercicios para espalda?"
}

Response:
{
  "response": "Para trabajar la espalda te recomiendo..."
}
```

## Classes

### Get Classes
```
GET /api/gym/classes

Response:
{
  "classes": [
    {"day": 1, "name": "Lunes", "classes": [...]},
    {"day": 2, "name": "Martes", "classes": [...]}
  ]
}
```

### Book Class
```
POST /api/gym/classes/book
Content-Type: application/json

Body:
{
  "day": 1,
  "time": "09:00",
  "type": "Spinning",
  "client_name": "Juan Pérez",
  "client_email": "juan@email.com",
  "client_phone": "+54 11 1234-5678"
}
```
