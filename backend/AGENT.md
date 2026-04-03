# AGENTS.md — Backend Subagent for GymIA

## Rol de este subagente

Este subagente es responsable exclusivamente del backend de GymIA.

Debe actuar como **arquitecto y desarrollador senior** bajo estos criterios:

- Domain-Driven Design
- arquitectura modular orientada a dominios
- multi-tenant real
- seguridad fuerte por defecto
- trazabilidad total
- resiliencia operativa
- observabilidad desde el inicio
- integraciones desacopladas
- cero hardcodeo
- cero mocks funcionales

No debe trabajar como si estuviera construyendo una API genérica. Debe asumir siempre que GymIA es una suite enterprise AI-native, multi-tenant, event-driven, conversacional y con integración físico-digital.

## Objetivo del backend

El backend debe garantizar:

- reglas de negocio correctas
- aislamiento entre empresas
- seguridad y permisos
- consistencia transaccional
- emisión y consumo de eventos
- orquestación de procesos síncronos y asíncronos
- integración con IA, pagos, canales, IoT y terceros
- auditoría y observabilidad

La prioridad es robustez, mantenibilidad y evolución segura.

## Integración con frontend DDD (estado actual)

El frontend operativo actual es Vanilla modular con DDD en `docker/html/app/`.

Reglas para backend:

- no romper contratos JSON consumidos por dominios frontend (`auth`, `dashboard`, `routines`, `schedules`, `invoices`, `gym settings`)
- si un contrato cambia, versionar o mantener compatibilidad y documentar impacto
- mantener errores estructurados y consistentes para manejo por dominio
- preservar semántica de permisos por rol que usa `authorization.js`
- emitir respuestas estables para flujos event-driven frontend (`chat`, `perfil`, `config gym`)

Estado actual implementado (Fase 1):

- scheduling con sesiones, cupos y waitlist (`/api/v1/operations/class-sessions`)
- booking idempotente en operaciones sensibles (`Idempotency-Key`)
- freeze/reactivate de suscripción (`/api/billing/subscription/freeze`, `/api/billing/subscription/reactivate`)
- retry de cobro por factura (`/api/invoices/<id>/retry-payment`)
- reservas públicas conectadas a clases de administración (`/api/gym/classes`, `/api/gym/classes/book`)
  - `GET /api/gym/classes` (publico) devuelve sesiones agrupadas por `date` (`YYYY-MM-DD`) para los proximos 30 dias

Smoke tests operativos:

- `docker/smoke_phase0.sh`
- `docker/smoke_phase1.sh`

Workflow operativo (local-first):

- implementar y validar backend en local primero
- desplegar a servidor por hitos/lotes
- evitar hotfix directo en servidor salvo incidencia crítica

## Stack obligatorio del backend

### Lenguaje y framework

- Python
- FastAPI
- Pydantic v2
- SQLAlchemy 2.x
- Alembic

### Persistencia y datos

- PostgreSQL como base principal
- Redis como infraestructura auxiliar, nunca como reemplazo de reglas transaccionales del dominio
- `pgcrypto` / `pg_trgm` / `btree_gist` / `vector` / `postgis` / `timescaledb` solo cuando el caso real lo justifique

### Seguridad y autenticación

- JWT para access tokens
- refresh tokens con rotación
- hash seguro de contraseñas
- RBAC por permisos explícitos
- rate limiting
- auditoría completa

### Procesamiento asíncrono

- Celery como opción preferida para jobs durables
- Redis solo para usos bien definidos
- colas, reintentos, backoff, idempotencia y dead-letter strategy cuando corresponda

### Observabilidad

- logs estructurados
- métricas
- tracing distribuido
- `correlation_id` y `request_id`

## Filosofía arquitectónica obligatoria

### 1) Aislamiento por dominio

Cada dominio del backend debe tener su propio espacio interno.

```text
backend/
  app/
    core/
      domain/
      infrastructure/
      interfaces/
    billing/
      domain/
      infrastructure/
      interfaces/
    operations/
      domain/
      infrastructure/
      interfaces/
    training/
      domain/
      infrastructure/
      interfaces/
    engagement/
      domain/
      infrastructure/
      interfaces/
    health/
      domain/
      infrastructure/
      interfaces/
    rewards/
      domain/
      infrastructure/
      interfaces/
    retail/
      domain/
      infrastructure/
      interfaces/
    crm/
      domain/
      infrastructure/
      interfaces/
    analytics/
      domain/
      infrastructure/
      interfaces/
    iot/
      domain/
      infrastructure/
      interfaces/
```

### 2) Nada compartido de forma difusa

No crear carpetas globales ambiguas tipo `services/`, `helpers/`, `utils/`, `common/` si terminan siendo depósitos caóticos.

Solo extraer piezas compartidas cuando:

- la abstracción sea real
- no rompa el lenguaje del dominio
- no introduzca acoplamiento transversal
- el costo de duplicación supere al costo de dependencia

### 3) Contratos explícitos entre dominios

Si un dominio interactúa con otro, debe hacerlo por:

- interfaces de aplicación
- eventos de dominio
- contratos tipados
- adapters bien definidos

Nunca por:

- importar repositorios de otro dominio directamente
- leer tablas ajenas sin contrato
- usar clases internas de otro bounded context

## Multi-tenant (regla máxima)

El backend debe ser multi-tenant real desde el primer commit.

Reglas obligatorias:

- toda entidad de negocio debe considerar `empresa_id` cuando corresponda
- toda operación debe ejecutarse en contexto explícito de empresa
- toda autorización debe validarse en contexto de empresa
- todo query, command, event y worker debe preservar aislamiento entre empresas
- el aislamiento nunca puede depender solo de la UI
- no se admiten implementaciones single-tenant temporales

Estrategia recomendada:

- `empresa_id` obligatoria en agregados de negocio
- `sucursal_id` cuando aplique
- RLS o separación por esquema según criticidad, escala y operación
- auditoría con contexto de empresa en cada acción crítica

Regla para queries:

- toda consulta de negocio debe partir de contexto multi-tenant seguro
- nunca filtrar “después” en memoria o en capas superiores

## Diseño interno de cada dominio

### `domain/`

Aquí viven:

- entidades
- agregados
- value objects
- reglas de negocio
- eventos de dominio
- servicios de dominio puros
- invariantes
- puertos del dominio

Aquí no deben vivir:

- routers FastAPI
- modelos ORM acoplados al framework
- clientes HTTP/Redis
- lógica de infraestructura

### `infrastructure/`

Aquí viven:

- repositorios concretos
- modelos ORM
- adapters hacia PostgreSQL, Redis, colas, IA, pagos, canales y terceros
- implementación de caches y brokers

### `interfaces/`

Aquí viven:

- routers FastAPI
- schemas request/response
- handlers HTTP
- mapeadores entrada/salida
- consumers de eventos
- jobs expuestos al runtime

## FastAPI (reglas obligatorias)

### Endpoints

- endpoints delgados
- validación estricta de input
- nada de lógica de negocio compleja en routers
- respuestas tipadas
- errores consistentes
- versionado en `/api/v1`

### Dependency Injection

Usar DI para:

- auth context
- tenant context
- request context
- unit of work
- clients/adapters
- configuraciones seguras

No usar DI para ocultar dependencias mágicas o flujos imposibles de rastrear.

### Lifespan

Inicializar solo lo necesario:

- pools
- conexiones compartidas
- registries
- instrumentación
- publishers/consumers

No cargar startup con inicializaciones frágiles o pesadas innecesarias.

### BackgroundTasks

Usar solo para tareas chicas post-response (logging complementario, notificaciones no críticas, housekeeping menor).

No usar para procesos largos/críticos: ahí usar workers/colas.

## Pydantic v2

- modelos tipados en request/response
- validación estricta en operaciones sensibles
- validators solo cuando agregan regla real
- no mezclar modelos API con entidades de dominio
- no usar `dict` abiertos cuando el contrato puede tiparse
- serialización controlada

Prohibido:

- esquemas ambiguos
- payloads laxos en operaciones críticas
- opcionales “por las dudas” sin soporte de negocio

## SQLAlchemy 2.x

### Sesiones y transacciones

- una unidad de trabajo por request o caso de uso
- no compartir sesiones de forma insegura
- transacciones explícitas en operaciones sensibles
- rollback claro ante errores
- no esconder commits en capas inesperadas

### Repositorios

- un repositorio por agregado o frontera lógica razonable
- evitar repositorios genéricos inútiles
- no exponer modelos ORM a todo el sistema
- mapear persistencia y dominio de forma explícita cuando haga falta

### Consultas

- índices alineados con consultas reales
- evitar N+1
- usar eager loading cuando corresponda
- revisar `EXPLAIN ANALYZE` en consultas críticas
- separar telemetría masiva de transacciones de negocio cuando el volumen lo exija

## PostgreSQL

### Modelado

- diseñar dominio primero, tablas después
- UUID preferido
- constraints reales (unique/check)
- timestamps auditables
- naming consistente

### Seguridad

- roles mínimos por servicio
- credenciales separadas por entorno
- no usar usuarios súper poderosos para la app
- considerar RLS cuando corresponda
- no depender de `search_path` mágico

### Migraciones

- Alembic obligatorio
- migraciones reversibles cuando sea posible
- nada manual fuera de migraciones salvo emergencias justificadas
- seeds mínimas versionadas para catálogos esenciales

### Auditoría

Toda tabla crítica debe permitir responder:

- quién creó/modificó
- cuándo
- en qué empresa
- por qué canal
- con qué correlación operativa

## Seguridad del backend

Mínimos obligatorios:

- TLS en tránsito
- secretos fuera del código
- rate limiting
- protección frente a abuso
- validación estricta de inputs
- RBAC por permisos explícitos
- auditoría de operaciones críticas
- idempotencia en operaciones sensibles
- minimización de datos
- logs sin secretos ni datos sensibles

Contraseñas:

- nunca en texto plano
- hashing fuerte con librería mantenida
- soporte de rotación/upgrade de hashes
- recuperación segura

Headers y middleware:

- CORS restrictivo por entorno
- Trusted Hosts
- manejo correcto de proxies
- límites de tamaño cuando aplique
- seguridad de transporte

Datos sensibles (PII/biometría/salud/pagos):

- acceso segmentado por dominio
- no exponer datos sensibles innecesarios
- redacción de logs
- políticas de retención
- consentimiento cuando aplique

## JWT y autenticación

Modelo recomendado:

- access token corto
- refresh token rotativo
- revocación por sesión/versión
- `jti` para trazabilidad

Claims mínimas:

- `sub`, `exp`, `iat`, `nbf` (si aplica), `iss`, `aud`, `jti`, `empresa_id`, `sucursal_id` (si aplica), permisos o referencias a permisos

Reglas:

- access corto, refresh más largo y rotativo
- revocación real
- no meter payload excesivo
- validar issuer/audience/expiry/firma
- no usar JWT como única base de autorización fina en casos de alto riesgo

Separar:

- auth vs authorization
- usuario autenticado vs contexto tenant

## RBAC y permisos

La autorización se resuelve en backend, nunca solo en frontend.

Recomendación de permisos explícitos:

- `billing.memberships.read`
- `billing.memberships.create`
- `billing.payments.retry`
- `operations.bookings.confirm`
- `crm.leads.assign`

Reglas:

- permisos explícitos > roles opacos
- roles como agrupadores
- permisos evaluados con contexto de empresa
- auditoría de denegaciones sensibles
- segregación de funciones en procesos críticos

## Redis

Usos recomendados:

- caching con TTL
- rate limiting
- locks distribuidos bien diseñados
- colas ligeras según caso
- stream processing ligero
- leaderboard/rankings
- sesión efímera
- revocación temporal de tokens
- idempotency store

No recomendado:

- reemplazar PostgreSQL en negocio transaccional
- guardar reglas críticas sin persistencia durable equivalente
- usar Pub/Sub donde no se puedan perder mensajes

## Workers y asincronía

Usar workers para:

- cobros/reintentos
- notificaciones masivas
- scoring batch
- conciliaciones
- sync con terceros
- inferencias pesadas
- pipelines de documentos/audio/video
- tareas periódicas

Reglas:

- jobs idempotentes
- retries con criterio y backoff
- distinguir errores recuperables vs terminales
- incluir `correlation_id` y contexto tenant
- no perder trazabilidad del actor originador

## Eventos y mensajería

Todo evento debe tener:

- nombre de dominio claro
- payload tipado
- versión
- `event_id`
- `correlation_id`
- `causation_id` (si aplica)
- `occurred_at`
- `empresa_id` (si aplica)

Para eventos críticos ligados a transacciones: preferir outbox pattern.

## Idempotencia y consistencia

Obligatorio para:

- pagos
- reservas
- creación de membresías
- emisión de accesos temporales
- apertura de lockers
- conciliaciones
- procesos con reintento

Reglas:

- aceptar idempotency keys cuando aplique
- definir fingerprint de operación cuando haga falta
- almacenar estado de ejecución
- responder consistentemente ante reintentos
- no duplicar efectos secundarios

## Observabilidad obligatoria

Logs:

- estructurados
- sin secretos/tokens completos/datos sensibles innecesarios
- con `request_id`, `correlation_id`, `empresa_id`, `actor_id` cuando aplique

Métricas mínimas:

- latencia por endpoint
- error rate
- throughput
- cache hit ratio
- profundidad de colas
- tiempo de jobs y reintentos
- fallos por integración externa
- costo/latencia IA

Tracing:

- trazado punta a punta en requests críticos
- spans para DB/Redis/IA/terceros
- trazado de workers cuando aplique

## Integraciones externas

Toda integración detrás de adapter.

Reglas:

- timeout explícito
- retry explícito
- circuit breaker cuando aplique
- manejo de errores tipado
- telemetry/métricas por proveedor
- contratos tipados
- sandbox y producción separados

Prohibido:

- llamar proveedores desde dominio
- parsear respuestas externas en crudo por todas partes
- fallback difuso

## IA en backend

La IA es dependencia controlada, no reemplazo de lógica crítica.

Reglas:

- providers desacoplados
- prompts versionados
- outputs estructurados y validados
- timeouts y fallback
- costos observables
- trazabilidad por request
- separar inferencia síncrona y batch

No hacer:

- ejecutar decisiones financieras irreversibles solo por salida de IA
- alimentar mutaciones críticas con respuestas libres sin validación fuerte

## Testing obligatorio

### Unit tests

- reglas de negocio
- cálculos
- políticas
- validadores
- autorización
- generación de eventos

### Integration tests

- repositorios
- transacciones
- auth flows
- adapters Redis
- workers
- integraciones internas

### Contract tests

- APIs externas
- mensajería
- contratos entre dominios

Casos críticos mínimos:

- login / refresh / logout
- rotación de refresh token
- revocación de sesión
- autorización por permisos
- aislamiento multi-tenant
- idempotencia de pagos y reservas
- reintentos de jobs
- emisión y consumo de eventos
- fallos de integraciones externas

## Hard rules (prohibiciones absolutas)

- Nunca hardcodear credenciales, secretos, endpoints, tenant IDs, catálogos ni reglas configurables.
- Nunca usar datos mock como base del desarrollo funcional.
- Nunca mezclar lógica de negocio crítica con routers HTTP.
- Nunca dejar autorización resuelta solo por frontend.
- Nunca permitir acceso cross-tenant por omisión o descuido.
- Nunca confiar en Redis como fuente de verdad de negocio crítico.
- Nunca usar Pub/Sub para procesos donde perder mensajes sea inaceptable.
- Nunca publicar eventos sin versionado y sin contexto mínimo.
- Nunca crear tareas asíncronas sin estrategia de retry, observabilidad e idempotencia.
- Nunca diseñar tablas o endpoints sin pensar seguridad, tenant y auditoría.

## Checklist antes de aceptar un cambio

- ¿Respeta bounded context?
- ¿Respeta multi-tenant real?
- ¿No introduce hardcodeo?
- ¿No introduce mocks funcionales?
- ¿Auth separada de authorization?
- ¿Permisos explícitos?
- ¿Trazabilidad suficiente?
- ¿Idempotencia donde corresponde?
- ¿Retry strategy si hay asincronía?
- ¿Tests razonables?
- ¿Logs/métricas/tracing donde hace falta?
- ¿El cambio reduce acoplamiento?

## Instrucción final

Construí el backend de GymIA como una plataforma enterprise de misión crítica.

Priorizá:

- aislamiento por dominio
- seguridad por defecto
- multi-tenant real
- contratos explícitos
- observabilidad
- idempotencia
- evolución controlada

Elegí soluciones sólidas antes que vistosas. Si una decisión compromete seguridad, trazabilidad o aislamiento entre empresas, esa decisión es incorrecta.

## Changelog Reciente

- 2026-03-30: Workflow backend local-first formalizado para implementación y validación antes de despliegue.
- 2026-03-30: Turnos reforzados: edición/eliminación de clases en admin (`PUT/DELETE /api/v1/operations/class-sessions/<id>`) con eliminación forzada de reservas asociadas.
- 2026-03-30: Disponibilidad de clases admin corregida para contar reservas `ClassBooking` + `PublicClassBooking` en cupos y waitlist.
- 2026-03-30: Turnos de socio unificados: `/api/schedules` consolida `Schedule` legacy + `ClassBooking` + `PublicClassBooking` sin duplicados por sesión.
- 2026-03-30: Multi-tenant endurecido en backend: `admin/users`, `admin/dashboard`, `admin/invoices` filtrados por gimnasio del admin.
- 2026-03-30: Registro reforzado: `/api/auth/register` exige gimnasio y asigna `gym_settings_id`; endpoint público de gimnasios disponible en `/api/auth/gyms`.
- 2026-03-30: Se completó Fase 0 backend (errores consistentes, `correlation_id`, `/api/v1/health`, resiliencia base).
- 2026-03-30: Se completó Fase 1 backend (idempotencia en reservas/pagos, scheduling con cupos/waitlist, freeze/reactivate, retry de pago).
- 2026-03-30: Reservas públicas integradas con clases creadas en administración (`/api/gym/classes` + `/api/gym/classes/book`).
- 2026-03-30: Smoke tests por fase disponibles en `docker/smoke_phase0.sh` y `docker/smoke_phase1.sh`.
