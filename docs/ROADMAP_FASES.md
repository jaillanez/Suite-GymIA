# Roadmap por Fases - GymIA

Documento de referencia rápida para retomar trabajo por etapas en nuevos chats/sesiones.

## Resumen ejecutivo

- Fase 0: completada
- Fase 1: completada
- Fase 2: completada
- Fase 3+: pendiente

---

## Fase 0 (Base técnica) - Completada

Objetivo: estabilidad base y comportamiento consistente.

Implementado:

- manejo de errores más consistente
- `correlation_id` por request
- health versionado (`/api/health`, `/api/v1/health`)
- timeouts y manejo robusto de errores en cliente HTTP frontend

Validación:

- `docker/smoke_phase0.sh`

---

## Fase 1 (Operación core) - Completada

Objetivo: robustecer operación de reservas, pagos y administración.

Implementado:

- permisos admin/cliente en backend
- idempotencia en operaciones sensibles (reservas/pagos)
- sesiones de clases con cupos y waitlist
- promoción automática de waitlist al liberarse cupo
- freeze/reactivate de suscripción
- retry de pago de factura
- reservas públicas conectadas a clases creadas en administración

Validación:

- `docker/smoke_phase1.sh`

---

## Fase 2 (UX + asistente + orden de producto) - Completada

Objetivo: mejorar experiencia de uso y claridad operativa.

Implementado:

- frontend modular DDD consolidado en `docker/html/app/`
- router y permisos por vista
- event bus de UI y eventos tipados
- contratos base con JSDoc
- topbar dinámico por sección
- centro de notificaciones en dashboard
- acciones rápidas para GymIA Chat
- mejoras UX en reservas (estado lista de espera)

Notas de branding/logo:

- upload de logo habilitado con límite nginx ajustado
- reservas públicas muestran branding/logo por subdominio

---

## Fases pendientes (propuestas)

### Fase 3

- CRM comercial
- rewards/gamificación
- nutrition

### Fase 4

- command center (KPIs + alertas)
- mejoras avanzadas de analítica

### Fase 5

- IoT/hardware handshake
- wearables/sensores

---

## Cómo retomar en un nuevo chat

1. Leer este archivo (`docs/ROADMAP_FASES.md`).
2. Confirmar estado actual con:
   - `docker/smoke_phase0.sh`
   - `docker/smoke_phase1.sh`
3. Elegir la siguiente fase pendiente y desglosar en tareas pequeñas.

---

## Referencias clave

- `README.md`
- `AGENTS.md`
- `backend/AGENT.md`
- `docker/html/app/README.md`
