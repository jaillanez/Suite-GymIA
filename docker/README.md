# Docker Deployment - GymIA

## Requisitos

- Docker 20.10+
- Docker Compose 2.0+

## Estructura

```
Gymia/
├── docker/
│   ├── docker-compose.yml
│   ├── .env
│   └── nginx/
│       └── nginx.conf
├── backend/
│   ├── main_api/
│   │   ├── Dockerfile
│   │   └── ...
│   ├── facturacion_api/
│   │   ├── Dockerfile
│   │   └── ...
│   └── AGENT.md
└── ...
```

## Setup

1. **Configurar variables de entorno:**

```bash
cd ~/Projects/Gymia/docker
cp .env.example .env
nano .env  # Editar con tus credenciales reales
```

2. **Credenciales de Mercado Pago:**

Editá `.env` y agregá tus credenciales de Mercado Pago:
```
MP_ACCESS_TOKEN=your_actual_mp_access_token
MP_PUBLIC_KEY=your_actual_mp_public_key
```

3. **Levantar los contenedores:**

```bash
docker-compose up -d --build
```

4. **Verificar que todo está corriendo:**

```bash
docker-compose ps
docker-compose logs -f api
```

## URLs

| Servicio | URL |
|----------|-----|
| App GymIA | http://localhost |
| API Principal | http://localhost/api |
| Facturación | http://localhost/facturacion |
| API Facturación | http://localhost/api/facturacion |
| Health Check | http://localhost/health |

## Comandos Útiles

```bash
# Ver logs
docker-compose logs -f

# Ver logs de un servicio específico
docker-compose logs -f api

# Reiniciar servicios
docker-compose restart

# Detener todo
docker-compose down

# Rebuild sin caché
docker-compose build --no-cache

# Acceder a PostgreSQL
docker exec -it gymia_db psql -U gymia_user -d gymia

# Acceder a shell del contenedor
docker exec -it gymia_api sh
```

## Base de Datos

PostgreSQL 16 en puerto `5432`:

```bash
# Connect
psql -h localhost -U gymia_user -d gymia

# Password (del .env)
# DB_PASSWORD=gymia_secure_password_2024
```

## Desarrollo

Para desarrollo local (sin Docker):

```bash
# API Principal
cd ~/Projects/Gymia/backend/main_api
pip install -r requirements.txt
python app.py

# API Facturación
cd ~/Projects/Gymia/backend/facturacion_api
pip install -r requirements.txt
python app.py
```

## Producción

Para producción, configurá:

1. **SSL certificates** en `nginx/ssl/`
2. **Dominio** en nginx.conf
3. **Variables de entorno reales** en `.env`
4. **Mercado Pago credentials de producción**

### SSL con Let's Encrypt

```bash
# Instalar certbot
brew install certbot

# Generar certificado (después de tener dominio)
certbot certonly --nginx -d gymia.tudominio.com
```

## Troubleshooting

**Error de conexión a DB:**
```bash
# Verificar que PostgreSQL está corriendo
docker-compose ps db

# Revisar logs
docker-compose logs db
```

**API no responde:**
```bash
# Verificar configuración
docker-compose exec api env

# Rebuild
docker-compose up -d --build api
```
