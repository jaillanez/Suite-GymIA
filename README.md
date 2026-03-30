# GymIA

Plataforma SaaS modular para gimnasios y estudios fitness, con enfoque multi-tenant, reservas, facturación y asistente IA.

## Estado actual

- Frontend web en arquitectura DDD modular (Vanilla) en `docker/html/app/`.
- Backend consolidado en `backend/main_api` y `backend/facturacion_api`.
- Fase 0 implementada (base técnica, errores consistentes, `correlation_id`, health versionado).
- Fase 1 implementada (permisos admin/cliente, idempotencia, sesiones con cupos y waitlist, freeze/reactivate, reservas públicas conectadas a clases de admin).

## Estructura del repositorio

```text
GymIA/
├── README.md
├── AGENTS.md
├── backend/
│   ├── AGENT.md
│   ├── main_api/
│   └── facturacion_api/
├── docker/
│   ├── docker-compose.yml
│   ├── nginx/
│   ├── html/
│   │   ├── index.html
│   │   ├── Menu.html
│   │   ├── reservas.html
│   │   └── app/
│   ├── smoke_phase0.sh
│   └── smoke_phase1.sh
└── docs/
```

## Requisitos

- Docker 20+
- Docker Compose 2+

## Inicio rápido

1. Levantar servicios:

```bash
cd docker
docker compose up -d --build
```

2. Si después del build hay 404/502 en web/API:

```bash
docker compose restart nginx
```

3. Ejecutar validaciones:

```bash
./smoke_phase0.sh
./smoke_phase1.sh
```

## URLs principales

- App web: `http://localhost`
- Login: `http://localhost/index.html`
- Dashboard: `http://localhost/Menu.html`
- Reservas públicas: `http://localhost/reservas.html` o `http://localhost/<subdominio>`
- API (proxy): `http://localhost/api`
- API principal directa: `http://localhost:5001`
- API facturación directa: `http://localhost:5002`

## Credenciales de prueba

- Admin: `admin@gymia.com` / `admin123`
- Cuenta Excelencia: `excelencia@gymia.com` / `Excelencia-159`

## Flujos ya implementados

- Gestión de clases por admin con cupos.
- Reserva de clases con lista de espera y promoción automática.
- Reserva pública conectada a clases creadas en Administración > Horarios.
- Idempotencia en reservas y pagos (`Idempotency-Key`).
- Facturación base con retry de pago de factura.
- Freeze/reactivate de suscripción.

## Smokes por fase

- `docker/smoke_phase0.sh`: salud de APIs, login, rutas principales.
- `docker/smoke_phase1.sh`: permisos, idempotencia, cupos/waitlist, freeze/reactivate.

## Documentación adicional

- Guía general del agente: `AGENTS.md`
- Guía backend: `backend/AGENT.md`
- Guías del frontend modular: `docker/html/app/README.md`
- Roadmap por fases: `docs/ROADMAP_FASES.md`
- Documentos funcionales/técnicos: `docs/`
