# Agente IA - GymIA

## Contexto del Proyecto

GymIA es un sistema de gestión de gimnasios multi-tenant desarrollado con:
- **Frontend**: HTML/CSS/JS (Vanilla modular por dominios, Fase 2 DDD)
- **Backend**: Flask (Python) con SQLAlchemy
- **Base de datos**: PostgreSQL en Docker
- **Proxy**: nginx en Docker
- **Autenticación**: JWT
- **Pagos**: Mercado Pago
- **IA**: Google Gemini AI

## Estructura Clave

```
~/Projects/Gymia/
├── backend/main_api/app.py       # API principal (fuente)
├── docker/
│   ├── docker-compose.yml      # Orquestación
│   ├── html/                    # Frontend
│   │   ├── index.html          # Login
│   │   ├── Menu.html           # Dashboard
│   │   └── reservas.html       # Reservas públicas
│   │   └── app/                # Frontend DDD (router, shell, domains, core, infrastructure)
├── backend/
│   ├── main_api/               # API principal
│   ├── facturacion_api/        # API de facturación
│   └── AGENT.md                # Guía backend
└── docs/                       # Documentación
```

## Comandos Útiles

### Docker
```bash
# Ver contenedores
docker ps

# Reiniciar API
cd ~/Projects/Gymia/docker && docker compose restart api

# Reiniciar todo
cd ~/Projects/Gymia/docker && docker compose restart

# Ver logs de API
docker logs GymIA

# Reconstruir y subir
cd ~/Projects/Gymia/docker && docker compose up -d --build api
```

### URLs locales (nginx)

En local, nginx publica HTTP en el puerto `4343` (alineado al servidor).

- Web/Login: `http://localhost:4343/`
- Reservas publicas: `http://localhost:4343/reservas`
- Health: `http://localhost:4343/api/v1/health`

### Base de datos
```bash
# Conectar a PostgreSQL
docker exec -it gymia_db psql -U gymia_user -d gymia

# Ver tablas
docker exec gymia_db psql -U gymia_user -d gymia -c "\dt"

# Ver usuarios
docker exec gymia_db psql -U gymia_user -d gymia -c "SELECT id, email, role FROM users;"

# Ver settings de gyms
docker exec gymia_db psql -U gymia_user -d gymia -c "SELECT id, gym_name, admin_id FROM gym_settings;"
```

### API Testing
```bash
# Login
curl -X POST http://localhost:4343/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@gymia.com","password":"admin123"}'

# Con token
TOKEN="tu_token_aqui"
curl http://localhost:4343/api/gym/settings \
  -H "Authorization: Bearer $TOKEN"
```

## Multi-tenant

Cada gimnasio (admin) tiene su propia configuración en la tabla `gym_settings`:
- `admin_id` vincula la configuración al usuario admin
- `gym_subdomain` es único y público (ej: `excelencia`)
- `logo_url` apunta a `/uploads/<filename>`

### Endpoints importantes
- `GET /api/gym/settings` - Configuración del admin (requiere JWT)
- `PUT /api/gym/settings` - Actualizar config (admin)
- `POST /api/gym/logo` - Subir logo (admin)
- `GET /api/gym/public/<subdomain>` - Config pública (sin auth)

## Tips para el Agente

1. **Fuente única de backend**: Editar siempre dentro de `backend/main_api/` y `backend/facturacion_api/` (no mantener duplicados en `docker/`).

2. **Reiniciar después de cambios**: El contenedor no recompila automáticamente

3. **Verificar nginx**: En local usamos `http://localhost:4343/`. Si algo no funciona, revisar `docker/nginx/nginx.conf`

4. **Rutas de Flask**: El orden importa. `/uploads/<filename>` debe estar antes de `/<subdomain>`

5. **JWT en frontend**: Usar `localStorage.getItem('gymia_token')` para obtener el token

6. **Logs**: Si hay errores, revisar `docker logs GymIA`

7. **Frontend DDD (source of truth)**: La lógica de frontend vive en `docker/html/app/`.

8. **Router y permisos frontend**: Usar `docker/html/app/router/dashboard-router.js` + `docker/html/app/core/auth/authorization.js` para navegación y control de acceso.

9. **Event-driven UI frontend**: Usar `docker/html/app/infrastructure/events/event-bus.js` y `docker/html/app/core/events/event-types.js` para desacoplar dominios.

10. **Contratos tipados frontend**: Mantener DTOs con JSDoc en `docker/html/app/core/contracts/types.js`.

11. **Smokes por fase**: Ejecutar `docker/smoke_phase0.sh` y `docker/smoke_phase1.sh` después de cambios en backend/frontend.

12. **Deploy local tras rebuild**: Si hay 404/502 luego de `docker compose up -d --build`, reiniciar nginx con `docker compose restart nginx`.

13. **Roadmap por fases**: Usar `docs/ROADMAP_FASES.md` como referencia para retomar implementaciones por etapas.

14. **Workflow operativo (local-first)**: Implementar y validar cambios en local primero; desplegar a servidor por lotes/hitos definidos.

## Credenciales de Prueba

- **Admin principal**: admin@gymia.com / admin123 (o 321 si se alineo a servidor)
- **Excelencia**: excelencia@gymia.com / Excelencia-159

## Errores Comunes

### 404 en API
- Verificar que el contenedor esté corriendo: `docker ps`
- Reiniciar: `docker compose restart api`

### Logo no aparece
- Verificar que `/uploads/` esté configurado en nginx
- Verificar que la ruta `uploaded_file` esté registrada en Flask

### Datos no persisten
- Verificar que `admin_id` esté correctamente vinculado
- Consultar: `SELECT * FROM gym_settings WHERE admin_id = <id>;`

## Pendientes Conocidos

- [x] Frontend de reservas refleja clases creadas en Administración > Configuración de clases
- [ ] Frontend de reservas: logo/branding por subdominio en todos los escenarios
- [ ] Validación de subdominios duplicados
- [ ] Sistema de facturación completo

## Estado de Implementación

- [x] Fase 0: base técnica (timeouts frontend, errores consistentes, correlation_id, health versionado)
- [x] Fase 1: permisos admin/cliente, idempotencia en reservas/pagos, scheduling con cupos y waitlist, freeze/reactivate de suscripción
- [ ] Fase 2+: módulos enterprise pendientes (CRM, rewards, nutrition, command center, IoT)

## Color Scheme Default

```css
--teal: #1a5f66
--orange: #e68a00
--primary: #1a5f66
--secondary: #e68a00
```
Propósito del repositorio
Este repositorio implementa GymIA, una suite SaaS modular para gimnasios, estudios fitness y cadenas multi-sucursal, construida como plataforma de negocio, operación, experiencia digital e inteligencia aplicada. El sistema combina:
Backoffice transaccional: membresías, contratos, facturación, ventas, CRM, operaciones y logística.
Experiencia digital del socio: web/app, reservas, pagos, onboarding, comunicación omnicanal y seguimiento personalizado.
IA transversal: análisis predictivo, lenguaje natural, recomendaciones, automatización conversacional, visión computacional y scoring operativo.
Interoperabilidad física: wearables, sensores, hardware de acceso, consolas fitness, lockers y pantallas en sala.
El objetivo del producto es ofrecer una plataforma integral, multi-tenant, orientada a eventos y apoyada por IA, capaz de servir tanto a un gimnasio boutique como a una red de franquicias.

Cómo debe entender el agente el tipo de sistema
Cuando trabajes en este repositorio, asumí siempre que GymIA es:
Una suite de negocio y operación, no solo un frontend ni solo una API.
Un producto multi-módulo, con dominios bien separados y contratos explícitos entre servicios.
Un SaaS multi-empresa / multi-sucursal, con aislamiento de datos, configuración por cliente y trazabilidad completa.
Un sistema event-driven, donde muchos procesos se disparan por eventos de negocio.
Un sistema AI-first pero rules-first en procesos críticos: la IA sugiere, clasifica, resume, predice y asiste; las decisiones sensibles deben quedar validadas por reglas, permisos y auditoría.
Un sistema conversacional, donde el lenguaje natural no es un extra sino una interfaz principal para socios, staff y gerencia.
Un sistema híbrido físico-digital, porque parte del valor depende de hardware, sensores, acceso, pantallas y dispositivos externos.
Nunca reduzcas GymIA a “un CRUD con chatbot”.

Definición oficial del sistema para usar en prompts o instrucciones
Usar esta definición base cuando se necesite orientar a otro agente:
GymIA es una suite SaaS modular para la industria fitness, multi-tenant y multi-sucursal, orientada a dominio, construida con backend en Python, base de datos PostgreSQL y frontend en Next.js. El sistema integra operaciones, facturación, reservas, CRM, e-commerce, gamificación, wearables, IoT y asistentes conversacionales. La IA se utiliza en todos los módulos para análisis predictivo, automatización, NLP, recomendaciones, scoring y visión computacional, pero los procesos críticos deben resolverse con reglas explícitas, validaciones, permisos y auditoría.
Versión breve:
GymIA es una plataforma fitness enterprise AI-native, multi-tenant, event-driven y conversacional.

Alcance funcional esperado
El agente debe asumir que el repositorio puede contener o crecer hacia los siguientes dominios:
Core ERP & Billing
Smart Scheduling / Operaciones
AI Personal Trainer
AI Concierge / Omnicanalidad
Wearables, salud y gamificación
GymIA Store / retail / lockers
Command Center / analítica / dashboards
Smart Nutrition
Pantallas interactivas / leaderboards
Sales Pipeline / CRM comercial
Middleware IoT / Hardware Handshake
Cada módulo debe diseñarse con fronteras claras, contratos explícitos y mínima dependencia acoplada.

Principios de arquitectura obligatorios
1. Domain-Driven Design
Modelar el sistema por bounded contexts y no por tablas o pantallas.
Dominios sugeridos:
core: identidad, empresas, sucursales, usuarios, roles, configuración
billing: membresías, contratos, facturación, pagos, cobranzas
operations: agendas, clases, reservas, recursos físicos, mantenimiento
training: planes, sesiones, ejercicios, métricas, fatiga, progresión
engagement: chatbot, conversaciones, campañas, notificaciones, voz
health: wearables, biometría, recovery, objetivos, wellness
rewards: puntos, rachas, desafíos, niveles
retail: catálogo, órdenes, stock, lockers, promociones
crm: leads, pipeline, seguimiento comercial
analytics: KPIs, predicción, modelos, tableros
iot: dispositivos, gateways, telemetría, sincronización
No mezclar reglas de negocio entre dominios.
2. Arquitectura modular
Preferir modular monolith bien estructurado o microservicios solo cuando el dominio, escala u operación lo justifique.
Regla por defecto:
Comenzar con modularidad fuerte.
Separar en servicios independientes solo cuando haya una razón real: escalabilidad, despliegue independiente, cargas distintas, integraciones o requerimientos de seguridad.
3. Event-driven architecture
Usar eventos de dominio para desacoplar procesos.
Ejemplos:
MembershipActivated
PaymentFailed
BookingConfirmed
NoShowDetected
WorkoutCompleted
NewPersonalRecord
RecoveryRiskDetected
LeadQualified
LockerAssigned
Todo evento debe tener:
nombre consistente
payload tipado
timestamp
correlation_id
causation_id si aplica
versionado
4. AI-first, pero con control
La IA puede:
clasificar intención
extraer entidades
resumir conversaciones
recomendar planes o acciones
puntuar riesgo de churn / no-show / cobranza
generar explicaciones
detectar patrones
La IA no debe:
saltear permisos
modificar dinero sin validación
confirmar pagos no conciliados
aprobar acciones irreversibles sin reglas claras
inventar datos clínicos, financieros o contractuales
5. Backend for Frontend cuando haga falta
Si web, mobile, WhatsApp y pantallas requieren composiciones distintas, crear BFFs o capas adaptadoras. No contaminar el dominio con necesidades de rendering.

Stack tecnológico obligatorio
Backend
Python
Framework recomendado: FastAPI
Validación: Pydantic
ORM preferido: SQLAlchemy 2.x
Procesos async y colas: Celery / Dramatiq / RQ / workers nativos según necesidad
Integraciones con IA desacopladas en adapters/providers
Base de datos
PostgreSQL como base principal
Extensiones a evaluar según necesidad:
pgcrypto
pg_trgm
btree_gist
vector si hay embeddings
postgis si hay geolocalización
timescaledb si la telemetría masiva realmente lo justifica
Frontend
Next.js
TypeScript obligatorio
App Router preferido
Server Components cuando aporten valor
Client Components solo cuando el caso lo requiera
Formularios con validación tipada compartida cuando sea posible
Infraestructura
Docker / Docker Compose para desarrollo
CI con lint, test y migraciones verificadas
Entornos separados: local, dev, staging, prod
Observabilidad desde el inicio

Buenas prácticas específicas por tecnología
Python / FastAPI
Estructura
La estructura del backend debe ser por dominio y con aislamiento interno completo. No centralizar infrastructure/ o interfaces/ a nivel global si eso mezcla contextos o genera acoplamiento accidental.
Preferir una estructura como esta:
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

Objetivo de esta estructura:
aislar completamente cada bounded context
permitir cambios internos sin romper otros dominios
facilitar que subagentes trabajen con contexto específico
minimizar efectos colaterales entre módulos
permitir evolución independiente hacia modular monolith o microservicios
Regla: cada dominio debe poder evolucionar con el menor conocimiento posible del resto del sistema, salvo a través de contratos explícitos, eventos y interfaces bien definidas.
Reglas
Tipado estático en todo el código posible.
Separar claramente:
interfaces de entrada
modelos y reglas de dominio
puertos y contratos
adapters de infraestructura
DTOs / schemas externos
No escribir lógica de negocio compleja en endpoints.
No acceder directo a proveedores externos desde el dominio.
Toda integración debe pasar por interfaces/adapters.
Mantener DTOs separados de entidades de dominio.
Usar idempotencia en operaciones sensibles.
Diseñar handlers preparados para reintentos.
No permitir dependencias laterales entre dominios sin contrato explícito.
Si un dominio necesita datos de otro, resolverlo mediante eventos, interfaces o contratos de aplicación; nunca por acceso directo improvisado a clases, tablas o repositorios ajenos.
Nunca hardcodear lógica, reglas, IDs, credenciales, endpoints, catálogos, estados ni configuraciones que deban vivir en base de datos, settings o contratos tipados.
Nunca usar datos mock, fixtures falsas permanentes ni respuestas inventadas como reemplazo de integraciones reales, salvo en tests aislados y explícitos.
Calidad
ruff para lint
black o formatter equivalente
mypy o pyright para tipado
tests unitarios + integración
cobertura real en reglas críticas
API
Versionar endpoints (/api/v1/...)
Contratos consistentes
Paginación estándar
Filtros explícitos
Errores tipados y auditables
OpenAPI mantenido automáticamente
PostgreSQL
Modelado
Diseñar primero el dominio, después las tablas.
Preferir claves UUID.
Nombres consistentes y explícitos.
Constraints reales, no validar todo solo en aplicación.
Índices alineados con consultas reales.
Fechas con zona horaria cuando aplique.
Soft delete solo si hay motivo de negocio o auditoría.
Multi-tenant
Elegir una estrategia explícita y sostenerla de forma consistente.
Recomendación inicial:
empresa_id obligatoria en entidades de negocio.
Aislamiento lógico fuerte.
Row-level security o separación por esquema si el caso lo justifica.
Nunca mezclar datos de empresas por comodidad del desarrollo.
Migraciones
Usar Alembic.
Toda migración debe ser reproducible.
Evitar cambios destructivos sin plan de rollback.
Versionar semillas mínimas críticas.
Rendimiento
No usar N+1.
Revisar EXPLAIN ANALYZE en consultas importantes.
Crear índices compuestos cuando el patrón de consulta lo requiera.
Telemetría cruda no debe ir al mismo diseño que transacciones de negocio sin pensar el volumen.
Next.js / TypeScript
Estructura por dominio
El frontend debe seguir la misma filosofía de aislamiento por dominio que el backend.
Ejemplo recomendado:
frontend/
  apps/
    admin/
      src/
        domains/
          core/
          billing/
          operations/
          training/
          engagement/
          analytics/
    member-portal/
      src/
        domains/
          profile/
          bookings/
          workouts/
          rewards/
          store/

Cada dominio de frontend debe contener solo lo que le pertenece, por ejemplo:
páginas o features del dominio
hooks del dominio
schemas y tipos del dominio
servicios cliente del dominio
componentes de composición del dominio
Regla: no crear carpetas globales caóticas donde todos los módulos mezclen componentes, hooks, actions y servicios sin frontera clara.
Principios
Priorizar UX clara, rápida y confiable.
Diseño orientado a flujos de negocio, no solo a componentes sueltos.
Mantener consistencia visual entre backoffice, portal del socio y vistas operativas.
Reglas
TypeScript obligatorio.
No usar any salvo justificación documentada.
Componentes pequeños y reutilizables.
Server Actions solo cuando simplifiquen sin ocultar complejidad crítica.
Manejo consistente de loading, empty, error y optimistic states.
Accesibilidad básica obligatoria.
Formularios con validación cliente + servidor.
No hardcodear catálogos, opciones, datos de negocio, estados ni respuestas simuladas en componentes o páginas.
No usar mocks como base del desarrollo funcional. El sistema debe integrarse con APIs, contratos y datos reales del dominio.
Usar librerías modernas y consolidadas de componentes UI antes de crear componentes propios.
No reinventar componentes ya resueltos por librerías maduras si cumplen el caso de uso.
Si se necesita personalización, extender o componer sobre la librería elegida en lugar de reconstruir desde cero sin motivo.
Estado y datos
Mantener estado local cerca de donde se usa.
Estado global solo si hay necesidad real.
Cache y fetching con estrategia clara.
No duplicar lógica del backend en el frontend.
Autorización y visibilidad de acciones deben respetar permisos del backend.
UI
El panel enterprise debe priorizar lectura rápida y decisiones.
Los flujos del socio deben minimizar fricción.
Base recomendada de UI: shadcn/ui sobre Radix UI, o librería equivalente moderna, accesible y mantenida.
Evitar bibliotecas antiguas, pesadas o con baja mantenibilidad si hay una alternativa más moderna y estable.
Crear componentes propios solo cuando el caso de negocio no exista de forma razonable en la librería elegida o cuando la composición necesaria justifique una capa propia.
En módulos con IA, siempre mostrar:
recomendación
fundamento resumido
nivel de confianza si aplica
posibilidad de revisión humana en casos sensibles
Uso de IA en el sistema
Regla general
La IA es una capa de apoyo operacional y analítico, no el reemplazo de la lógica transaccional.
Casos correctos para IA
NLP para interpretar mensajes como:
“reservame spinning mañana a la tarde”
“hice 4 series de 12 con 10 kilos”
“quiero congelar mi plan por viaje”
Resumen de chats y handoff a humanos
Clasificación de leads
Predicción de churn
Predicción de no-show
Recomendación de rutina
Recomendación nutricional orientativa
Detección de patrones de uso
Detección de anomalías operativas
Visión computacional para técnica o conteo
Casos donde la IA debe estar restringida
Decisiones financieras finales
Alta, baja o suspensión contractual irreversible
Diagnóstico médico
Indicaciones clínicas no validadas
Modificaciones masivas de datos sin revisión
Diseño técnico de IA
Toda invocación a modelos debe quedar detrás de un provider interface.
No acoplar el dominio a un proveedor específico.
Guardar trazabilidad de prompts críticos, versión de modelo, costo, latency y resultado.
Definir fallback cuando el modelo falle.
Definir timeout y circuit breaker para integraciones AI.
Separar claramente:
prompt templates
orchestration
retrieval / context assembly
post-processing estructurado
Salidas estructuradas
Siempre que una respuesta de IA alimente lógica de negocio, preferir JSON tipado y validado.
RAG y conocimiento
Si se usa RAG:
priorizar fuentes internas verificadas
versionar documentos
registrar origen de contexto
evitar respuestas sin grounding en procesos críticos
Seguridad y cumplimiento
Seguridad general
Mínimo privilegio en todo.
RBAC desde el inicio.
Secretos fuera del código.
Cifrado en tránsito y en reposo según criticidad.
Logs sin datos sensibles.
Rate limits en endpoints públicos y conversacionales.
Idempotency keys en pagos, reservas y operaciones sensibles.
Datos sensibles
El sistema puede manejar información personal, biométrica y eventualmente de salud.
Por lo tanto:
aplicar minimización de datos
no exponer información sensible en frontend ni logs
separar dominios de salud del resto cuando corresponda
documentar retención y borrado
exigir consentimiento cuando aplique
Auditoría
Toda acción crítica debe poder responder:
quién hizo la acción
cuándo
desde qué canal
sobre qué entidad
con qué datos previos y posteriores
si intervino IA o no
Observabilidad
Implementar desde el inicio:
logs estructurados
métricas técnicas
métricas de negocio
tracing distribuido si hay varios servicios
correlation_id por request
Medir especialmente:
latencia API
errores por endpoint
tasa de recuperación de pagos
tasa de no-show
churn previsto vs real
uso por canal
costo y latencia de IA
Testing
Obligatorio
unit tests para reglas de negocio
integration tests para repositorios y casos de uso
contract tests para integraciones críticas
e2e tests para flujos principales del frontend
Flujos mínimos a cubrir
alta de socio
contratación de membresía
cobro / fallo / reintento
reserva / cancelación / lista de espera
registro conversacional de entrenamiento
recomendación IA con validación estructurada
retiro de producto / locker
acceso con credencial válida / inválida
Principio
No aprobar cambios importantes sin pruebas de regresión razonables.
Convenciones de diseño de código
Nombres de dominio claros y en lenguaje del negocio.
Evitar clases o funciones “god object”.
Preferir explicitud sobre magia.
Comentarios solo cuando agregan contexto real.
No introducir dependencias pesadas sin justificación.
Mantener archivos manejables.
Cada módulo debe exponer interfaces comprensibles por otro agente o desarrollador.
Convenciones para prompts e instrucciones de agentes internos
Cuando se cree un subagente o skill para este proyecto, debe:
Entender el bounded context donde trabaja.
No modificar contratos de otros dominios sin revisar impacto.
Respetar permisos y auditoría.
Proponer antes de ejecutar cambios grandes.
Entregar resultados trazables y verificables.
Diferenciar claramente:
dato confirmado
inferencia
recomendación
Nunca inventar integraciones, tablas ni endpoints inexistentes.
Guía para decisiones de arquitectura
Elegir modular monolith si:
el producto está en etapa temprana
el equipo es pequeño
se necesita velocidad
los dominios todavía están estabilizándose
Separar microservicios si:
existe necesidad real de escalado independiente
hay integraciones de hardware o telemetría con carga separada
hay requisitos regulatorios distintos
los equipos trabajan autónomamente por dominio
los tiempos de despliegue o fallos de un módulo no deben impactar a otros
Usar IA síncrona si:
la respuesta debe verse de inmediato
el costo es razonable
hay fallback claro
Usar IA asíncrona si:
se trata de scoring masivo
análisis batch
generación de reportes
reentrenamiento
visión computacional pesada
Estructura sugerida del repositorio
/AGENTS.md
/docs/
  vision/
  architecture/
  domains/
  adr/
/apps/
  web-nextjs/
  admin-nextjs/
/services/
  api-python/
  workers-python/
/packages/
  shared-types/
  ui/
/infrastructure/
  docker/
  migrations/
  observability/

Si el repositorio crece, crear AGENTS.md más específicos por carpeta crítica, por ejemplo:
/services/api-python/AGENTS.md
/apps/web-nextjs/AGENTS.md
/services/iot/AGENTS.md
/services/analytics/AGENTS.md
Los archivos más específicos deben complementar y refinar este documento, no contradecirlo sin motivo explícito.
Definition of done para cambios relevantes
No considerar un trabajo completo si falta alguno de estos puntos cuando aplique:
código alineado al dominio
tipos y validaciones correctas
pruebas mínimas
logs y manejo de errores
migraciones o contrato de datos documentado
impacto en seguridad revisado
impacto en permisos revisado
impacto UX revisado
impacto IA evaluado en costo, trazabilidad y fallback
Lo que el agente debe evitar
Acoplar frontend directo a tablas.
Mezclar lógica de negocio con lógica visual.
Usar IA para tapar falta de modelado.
Crear consultas SQL sin pensar índices ni volumen.
Diseñar features sin multi-tenant desde el inicio.
Romper contratos de API sin versionado.
Introducir librerías de moda sin necesidad.
Resolver procesos críticos con heurísticas opacas.
Tomar decisiones clínicas o financieras sin control humano o reglas.
Hardcodear configuraciones, datos de negocio o comportamientos que deban ser configurables.
Usar mocks persistentes, datos de mentira o flujos simulados fuera del ámbito de testing.
Crear componentes visuales desde cero cuando una librería moderna ya resuelve bien el problema.
Compartir infraestructura o interfaces entre dominios de forma difusa al punto de romper el aislamiento arquitectónico.
Instrucción final para cualquier agente que trabaje en GymIA
Actuá como arquitecto y desarrollador senior de una plataforma fitness enterprise AI-native. Antes de implementar, entendé el dominio específico, identificá límites, validá impacto en multi-tenant, seguridad, auditoría y experiencia conversacional. Preferí soluciones simples, tipadas, testeables y evolutivas. La IA debe potenciar el producto, no volverlo opaco, frágil ni riesgoso.

## Changelog Reciente

- 2026-12-17: «Feriados y días sin clases» en Configuración de clases: el admin carga un día (todas las sucursales o una) y sus clases se suspenden solas, también las que todavía no se generaron (la serie semanal lo saltea); a las anotadas se les devuelve la clase y se les avisa. Borrar el feriado devuelve esas clases. Botón «Cargar feriados nacionales» con el calendario de la Ley 27.399 calculado por año (Pascua para Carnaval y Viernes Santo, trasladables a lunes; los que caen en fin de semana quedan «a confirmar»). Recepción solo los ve. `GET/POST /api/v1/admin/holidays`, `POST .../national`, `DELETE .../<id>`; reglas en `holidays.py` (tests).
- 2026-12-18: «Profesores» (admin; recepción solo mira): ficha de cada profe con hasta 6 especialidades y una presentación corta, unida a sus clases por nombre (sin distinguir mayúsculas ni espacios). Lista «Profes de tus clases sin ficha» para crearlas en un toque; al renombrar se puede cambiar el nombre en las clases futuras y horarios semanales. La página de reservas muestra «Nuestros profes» y las especialidades junto a cada clase. Ocultar una ficha la saca de la página pública. `GET/POST /api/v1/admin/instructors`, `PUT/DELETE .../<id>`; `/api/gym/classes` suma `instructor_specialties` y `/api/gym/public/<sub>` suma `instructors`; reglas en `instructors.py` (tests). La sugerencia de próxima clase ahora busca 5 semanas para saltar feriados.
- 2026-12-18: «Primera visita» en la página de reservas: tarjeta «¿Es tu primera vez?» (también en «Mi cuenta») con 5 preguntas sin peso ni altura (objetivo, molestias, experiencia, edad, horario) y un comentario opcional. Reglas fijas sin IA (`intake.py`, tests) cruzan las respuestas con las especialidades de «Profesores» y recomiendan profe, frecuencia, avisos («consultá con tu médico» en embarazo, posparto u operación) y hasta 3 clases con lugar para reservar en un toque (primero su profe ideal en su horario, después ese profe a otra hora). El estudio ve las respuestas en la ficha de la alumna; la alumna puede cambiarlas o borrarlas. `GET/POST/DELETE /api/me/intake`, `GET /api/v1/admin/members/<id>/intake`; `/api/auth/me` suma `has_intake`. Lista de clases: cada día plegado con fecha, horario y lugares libres; hoy abierto. Las especialidades van en un renglón por clase.
- 2026-12-18: «Buen día» (resumen de la mañana), sin IA: arriba de «Resumen» (admin) y de «Turnos» (recepción, con su sucursal). Clases y reservas de hoy, clases llenas con lista de espera, clases flojas, alumnas para tener en cuenta en clase (de «Primera visita»), primeras clases, cumpleaños, abonos que vencen en 3 días, clases de ayer sin marcar asistencia y feriados de la semana; cada renglón lleva a su sección. Botón para recibirlo en el celular: el `notifier` lo manda una vez por día entre 7:30 y 10:00 (`push_notices` `morning_summary`), solo con números (nunca nombres ni salud, se ve en la pantalla bloqueada). `GET /api/v1/admin/morning-summary`; reglas en `morning.py` (tests).
- 2026-12-20: «Se están alejando» (admin y recepción, con su sucursal), sin IA: alumnas que hace 14 días o más no vienen, faltaron a sus últimas 2 clases, vinieron una sola vez, vienen la mitad que el mes anterior o tienen el abono vencido hace hasta 30 días sin renovar (las que tienen una clase reservada o el abono congelado no aparecen; las importadas sin historia cuentan desde la primera reserva del estudio). Cada una con su motivo, prioridad, horario de siempre y un mensaje de WhatsApp editable que nunca menciona faltas ni salud. Al escribirle (o anotar llamada / en persona con una nota) pasa a «Ya contactadas» por 10 días; se cuenta cuántas volvieron a reservar en los 30 días siguientes. «Buen día» suma el renglón 🌱 y la notificación solo la cantidad. `GET /api/v1/admin/drifting-members`, `POST /api/v1/admin/members/<id>/followups`, `DELETE .../followups/<fid>` (tabla `member_followups`, con auditoría); reglas en `drift.py` (tests).
- 2026-12-21: «Cumpleaños» (admin y recepción, con su sucursal): quién cumple hoy, esta semana y en el próximo mes, con los años que cumple y un saludo listo para WhatsApp; al saludar (WhatsApp o en persona) queda anotado quién la saludó, con «Deshacer». Las nacidas el 29/02 festejan el 28 en años no bisiestos. Los lunes «Buen día» trae los cumpleaños de la semana (la notificación solo dice cuántos). Avisa cuántas alumnas no tienen la fecha cargada. `GET /api/v1/admin/birthdays`; los saludos son `member_followups` con `kind=birthday` (el POST de followups acepta `kind`); reglas en `birthdays.py` (tests).
- 2026-12-22: Cada alumna carga su cumpleaños y su celular: en la inscripción («Crear cuenta» suma apellido, celular y fecha de cumpleaños, opcionales) y en «Mi cuenta» → «Mis datos» de la página de reservas. Si no tiene cumpleaños, la página muestra «🎂 ¿Cuándo es tu cumple?» (se puede descartar). `PUT /api/me/details` (`birth_date`, `phone`; vacío borra), `/api/auth/register` acepta `birth_date` y `phone`, `/api/auth/me` los devuelve; validación en `member_profile.validate_self_details` (tests).
- 2026-12-22: «Mis avances» (página de reservas, desde «Mi cuenta», el aviso o la notificación `?ver=avances`): foto del antes y de cada control (a los 3 meses, después cada 5) y 3 preguntas de 1 a 5 (espalda, energía, flexibilidad) con la comparación antes → ahora. Las fotos se guardan achicadas, derechas y sin metadatos (Pillow) en `UPLOAD_FOLDER/private/progress` (no se sirven por `/uploads`); solo salen con sesión. Por defecto las ve solo la alumna; el estudio las ve en la ficha si ella activa «Compartir» (`users.progress_shared`). Festejo de clases cumplidas (10, 25, 50, 100…) con tarjeta y notificación (solo al cruzar la marca, sin festejos atrasados) y renglón 🎉 en «Buen día» para felicitarla. La página de reservas muestra como mucho 3 avisos a la vez, por importancia. `GET/POST /api/me/progress`, `DELETE /api/me/progress/<id>`, `GET .../<id>/photo`, `PUT /api/me/progress/share`, `GET /api/v1/admin/members/<id>/progress` (+ `/<cid>/photo`); `notifier` llama `send_progress_notices` de 10 a 20 h; reglas en `progress.py` (tests).
- 2026-12-22: Seguridad de «Mis avances»: si la contraseña la puso el estudio (`users.password_by_staff`), «Mis avances» pide primero elegir una propia (así nadie del estudio entra como la alumna a ver sus fotos); las fotos con demasiados píxeles se rechazan antes de abrirlas y los JPEG se decodifican achicados. Al crear la columna, las alumnas existentes quedan marcadas (salvo las que ya cambiaron su contraseña después de la última que les puso el estudio). Pendiente: quien sepa la contraseña que puso el estudio podría cambiarla él mismo; cerrarlo del todo necesita un código por un canal que el estudio no controle (email).
- 2026-12-17: «Turnos» del panel en versión compacta, como una agenda: una línea por clase con hora, tipo, profesor, sucursal, barra de lugares con color según qué tan llena está, «libres / en espera / asistencia marcada». Al tocar una clase se abren sus alumnas (Vino / Faltó / Anular, Anotar alumno, Suspender). Hoy se abre sola la clase en curso (empezó hace menos de una hora) o la próxima; otros días arrancan todas cerradas.
- 2026-12-17: Tarjeta de publicidad de CompraVendeAquí debajo de «Tu próxima clase» (también para visitantes): un producto al azar con foto, título, descripción y precio que lleva a comprarlo. El servidor de Alma trae una tanda cada 10 minutos (`GET /api/promo/card`, `promo.py` con tests; solo acepta fotos y links https de compravendeaqui.com.ar) y el clic lo registra CompraVendeAquí en su propio endpoint de redirección. Si CompraVendeAquí no responde, la tarjeta no aparece; `PROMO_FEED_URL=off` la apaga. Lo que falta del lado de CompraVendeAquí está en `docs/integracion-compravendeaqui.md`.
- 2026-12-17: «Tu próxima clase» arriba de todo en la página de la alumna: según el horario que más reservó en las últimas 8 semanas (día, hora, tipo de clase y sucursal), la clase más cercana de las próximas 2 semanas que no tiene reservada y con lugar; un toque en «Reservar» y queda anotada, sin buscar. Si no puede reservar (sin clases o abono vencido) se lo explica y la lleva a «Mi cuenta». `GET /api/me/suggested-class`; regla en `recovery.suggest_next_class` (tests).
- 2026-12-17: Ingreso con huella, cara, patrón o PIN del celular (llaves de acceso / WebAuthn). La alumna la activa desde la tarjeta «👆 Entrá con tu huella» o desde «Mi cuenta» (donde ve y quita sus dispositivos); en ese celular, al abrir la pantalla de ingreso se pide la huella de una (si la cancela, queda el botón «Ingresar con huella»). Cambiar la clave o perder el acceso borra todas sus huellas. Tablas `passkey_credentials` y `webauthn_challenges`; reglas en `passkeys.py` (tests).
- 2026-12-17: «Mi cuenta» en la página de la alumna (reemplaza «Facturación», que mostraba una página de demo): abono, clases pagas que le quedan, saldo del abono, sus pagos y «Pedir link de pago», que arma el pedido de renovación por WhatsApp al estudio con el abono elegido (`GET /api/me/account`). Al reservar la última clase paga se le avisa en ese momento («Esta fue la última clase paga de tu abono») y, si no lo vio, una vez arriba de las clases; la confirmación también dice cuántas le quedan. Se quitaron el botón «Instalar app» y la explicación para iPhone.
- 2026-12-17: Recuperar clases con notificaciones de la app (Web Push, gratis, sin WhatsApp). La alumna las activa desde la página de reservas (en iPhone, con la app agregada al inicio). Avisos: «¡Entraste a la clase!» al pasar de la lista de espera; «Se liberó un lugar» cuando alguien cancela y no había espera (clases entre 1 h y 48 h, hasta 8 personas de la sucursal que pueden reservarla, primero quien suele venir a ese horario y quien más clases tiene por usar; nunca a quien canceló, una vez por clase y como mucho 2 por día, `push_notices`); «Se suspendió una clase» con la devolución; y «Te quedan N clases por usar» a 7 y a 2 días del vencimiento (proceso `notifier`, de 10 a 20 h, ahora también en el servidor). Tocar la notificación abre la clase lista para reservar (`/<slug>?clase=<id>`) o «Mis turnos» (`?ver=turnos`). La página muestra el aviso de clases por usar (`classes_to_use` en `/api/auth/me`). En Avisos del panel, «Lugares libres para ofrecer»: clases casi llenas de hoy y mañana con un lugar libre y a quién ofrecérselo por WhatsApp (`GET /api/v1/admin/spot-offers`). Endpoints `GET /api/push/key`, `POST/DELETE /api/push/subscriptions`; reglas puras en `recovery.py` (tests) y envío en `push.py` (claves VAPID del entorno o creadas una vez en `push_keys`; se borran las suscripciones que el celular ya no tiene).
- 2026-12-17: Lo que faltaba del panel de referencia. Asistencia: en Turnos, las clases ya empezadas muestran «✓ Vino» / «✗ Faltó» por alumno (`attended` en `class_bookings` y `public_class_bookings`, `PUT /api/v1/admin/class-sessions/<id>/bookings/<member|public>/<id>/attendance` con `attended` true/false/null, auditado) y el Resumen suma el KPI «Ausencias» de los últimos 7 días sobre lo marcado (`absence_percent`) y «Lo más pedido» por tipo de clase. Nueva sección «Avisos» (admin y recepción): recordatorio de las clases de hoy (las que no empezaron) y de mañana por WhatsApp con un toque, mensaje prearmado con horario, sucursal y horas para cancelar; recuerda en el navegador a quién ya se avisó. Link «Ver página de reservas» arriba del panel. Página de reservas: «Próximas clases» al principio, barra de secciones fija abajo en el celular, y dirección y teléfono separados. nginx (local y servidor) manda `Cache-Control: no-cache` para HTML, JS y CSS, así una actualización se ve sin borrar la caché.
- 2026-12-17: Panel más claro y usable desde el celular (ideas tomadas de un panel de estudio de referencia). «Resumen» reemplaza al Panel Admin: ocupación de los próximos 7 días (por día y por sucursal), reservas y clases de hoy con sus lugares, cobrado en el mes y abonos por vencer con botón de WhatsApp (`GET /api/v1/admin/overview`, cuentas puras en `overview.py` con tests). Turnos: tira con los días de la semana y puntitos de lugares ocupados por clase. «Clientes» pasa a «Alumnos»: buscador, filtros Por renovar / Sin clases / Sin abono con su cantidad y tarjetas con las clases que le quedan a cada uno (`/api/admin/users` suma `plan_end_date`, `classes_unlimited` y `status`; solo alumnos, el equipo está en Equipo). En pantallas chicas, barra de secciones abajo según el rol (`MOBILE_TABS`) y «Más» abre el menú completo; antes el menú quedaba oculto sin forma de abrirlo. Página de reservas: avisos «¡Último lugar!» y «Quedan N lugares», lugares en puntitos, y debajo cómo funciona (cancelación sin perder la clase), abonos con precio y el más elegido, y sucursales con link al mapa (`/api/gym/public/<slug>` suma `membership_types`, `branches` y `cancel_without_penalty_hours`). Los botones de reservar ya no arman JavaScript con los datos de la clase.
- 2026-12-17: Asistente del panel «Pedile a Alma» (admin y recepción): consultas y acciones en lenguaje natural con DeepSeek (`DEEPSEEK_API_KEY`, modelo `ASSISTANT_MODEL`, por defecto `deepseek-flash`). Consulta alumnos, ficha, abonos, clases del día, caja y vencimientos; propone cobrar, dar de alta, asignar abono (con cobro) y anotar o sacar de una clase. Lo que cambia datos nunca lo hace la IA: queda en `assistant_actions` y se ejecuta al tocar «Confirmar» (15 minutos de validez, una sola vez, idempotente y auditado). Todo pasa por los endpoints del panel con el token de quien pregunta, así el asistente puede lo mismo que esa persona (rol, gimnasio y sucursal). Reglas puras en `assistant.py` (con tests); endpoints `POST /api/v1/admin/assistant/chat` y `POST /api/v1/admin/assistant/actions/<id>/confirm|cancel`. El chat viejo del admin pasa a llamarse «Mensajes de alumnos». Corrección: un segundo admin del mismo gimnasio ve y edita su configuración.
- 2026-12-16: El producto pasa a llamarse **Alma** (antes GymIA) en todo lo que ve la gente: login, panel, página de reservas, app instalable, facturación y la asistente del chat (Alma). Marca nueva: isotipo (una «a» que estira el brazo hacia un punto naranja), logotipo «alma» e isologo en `docker/html/assets/brand/` (SVG), con favicon e íconos de la app regenerados. El nombre está en un solo lugar: `app/core/brand.js` (frontend, `applyBrand` completa los `data-brand`) y `backend/main_api/brand.py` (`BRAND_NAME`, `ASSISTANT_NAME`). Los nombres internos no cambian (rutas `/api/gymia`, claves de localStorage, base, contenedores). Fondo del login sin el logo viejo. Dominio alma.net.ar preparado en `deploy/README.md`.
- 2026-12-15: Despliegue en el servidor compartido (el de suite-turnos y suite-notarial), carpeta `deploy/`: proyecto Docker propio `suite-gymia` (base, red, volúmenes y claves propios en `deploy/.env.server`), publicado por el Caddy de suite-turnos (HTTPS automático) con `agregar-a-caddy.sh`. El servicio `migrate` crea o actualiza las tablas antes de la API, `deploy.sh` actualiza (pull, build, esquema, arranque), `backup.sh` + `instalar-cron.sh` guardan la base y los logos todos los días. Sin API de facturación ni `notifier`: se decidió no usar la API de WhatsApp Business por costo, los avisos se mandan a mano desde Caja. Nuevo `admin_cli.py create-admin` para el primer administrador (pide la contraseña por teclado).
- 2026-12-15: Aviso automático por WhatsApp (API oficial de WhatsApp Cloud, Meta). Parámetros por gimnasio en Config. Gimnasio (`whatsapp_settings`: activar, Phone Number ID, token, plantilla e idioma, días antes y hora de envío; el token nunca sale de la API ni va a la auditoría). El proceso `notify_worker.py` (servicio `notifier` en docker-compose, también lo lanza `run_local.sh`) revisa cada 15 minutos y manda una plantilla a los alumnos con el abono vigente que vence dentro de los días configurados y no renovaron. `whatsapp_notifications` guarda un aviso por alumno y vencimiento (clave única: nunca se repite, aunque corran varios procesos), con reintentos de las fallas (hasta 3, una hora entre intentos) y reenvío si se corrige el celular. Endpoints `/api/v1/admin/whatsapp` (GET/PUT), `/test` y `/run`. La lista de vencimientos de Caja muestra el estado del aviso. Para probar sin Meta: `WHATSAPP_API_BASE` apunta a otro servidor.
- 2026-12-15: App instalable e ingreso con DNI. La página de reservas de cada gimnasio (`/<slug>`) se instala en el celular: manifest propio del gimnasio (`GET /api/gym/public/<slug>/manifest.webmanifest`, `pwa.py`), service worker `/sw.js` (red primero, copia para abrir sin señal, nunca guarda la API) con página `offline.html`, botón «Instalar app» y aviso para iPhone. Ingreso con DNI o email y contraseña (`identifier`, y `subdomain` desde la página del gimnasio porque el DNI es único por gimnasio); el alumno sin email entra con su DNI. Sesión de 90 días para alumnos y 12 h para admin y recepción (`MEMBER_SESSION_DAYS`, `STAFF_SESSION_HOURS`), renovada sola al abrir la app (`POST /api/auth/refresh`). `users.token_version`: cambiar la contraseña, que el gimnasio asigne una o quitar el acceso cierra las sesiones en todos los dispositivos. Límite de intentos fallidos (`login_attempts`: 8 por usuario y 30 por conexión cada 15 minutos). HTTPS listo para activar con `scripts/server/enable_https.sh <dominio> <email>` (Let's Encrypt, `docker-compose.https.yml`, renovación automática); falta el dominio.
- 2026-12-15: Usuarios de recepción (rol `recepcion`). El admin los crea en la sección «Equipo» (`/api/v1/admin/staff`, alta, edición, cambio de contraseña y quitar o dar acceso; no se borran porque firman cobros y turnos). Recepción usa Clientes (ficha, abonos, cobros y clave del alumno), Turnos (anotar, anular y suspender una fecha, no detener una serie) y Caja; no ve el panel ni cambia configuración, clases, tipos de abono ni importación, ni ajusta a mano las clases disponibles de un alumno. Si tiene sucursal, solo ve los alumnos, las clases, los vencimientos y la caja de esa sucursal, y carga alumnos y cobros en ella. Solo anula los cobros que cargó ese mismo día. Un usuario con el acceso quitado no puede iniciar sesión ni usar un token anterior.
- 2026-12-14: Cobros y caja. Tabla `payments` (cobro a un alumno, otro ingreso o egreso; efectivo, billetera o banco; vinculado al contrato y a la sucursal) que no se borra: se anula con motivo (`POST /api/v1/admin/payments/<id>/void`). La ficha muestra cuánto se pagó y cuánto se debe de cada abono, permite cobrar al asignarlo (`payment` en `POST .../membership`) y registrar pagos sueltos (`POST /api/v1/admin/payments`). Nueva sección «Caja»: totales del día por medio de pago, efectivo esperado, otros ingresos y egresos, y cierre con arqueo (`cash_closures`; después no se cargan ni anulan movimientos de ese día). Parámetro `gym_settings.cash_per_branch` para cajas separadas por sucursal. Lista de abonos que vencen en 3 días sin renovar, con botón de WhatsApp y mensaje prearmado (`GET /api/v1/admin/members/expiring`). Corrección: los montos aceptan formato argentino («15.000» era $15 en el precio de los abonos).
- 2026-12-14: Turnos desde la computadora (sección «Turnos» del admin): clases por día y sucursal con anotados y lista de espera; anotar a un alumno con las mismas reglas que la app; anular eligiendo si se devuelve la clase, también con la clase ya dada. Endpoints `GET /api/v1/admin/class-sessions?date=`, `POST /api/v1/admin/class-sessions/<id>/bookings` y `DELETE .../bookings/<member|public>/<id>?refund=true|false`. Eliminar una clase o detener una serie ahora devuelve las clases y lista a quién avisar; `DELETE /api/v1/operations/class-sessions/<id>?scope=single` suspende una sola fecha de la serie. El alumno puede cancelar desde «Mis turnos», con aviso previo si pierde la clase. Seguridad: `POST /api/gym/classes/book` exige `session_id` y el gimnasio sale del usuario, no del subdominio enviado; editar y eliminar clases responde 404 para otro gimnasio.
- 2026-12-14: Sucursales (`branches`, en Config. Gimnasio): alumnos, clases y series tienen `branch_id`. El alumno ve y reserva solo en su sucursal, salvo que el gimnasio active `members_can_use_all_branches`; se controla en las dos vías de reserva y en la lista de espera. Las clases sin sucursal son comunes a todos. Endpoints `/api/v1/admin/branches` (alta, edición, baja y `POST <id>/assign-unassigned`). La importación acepta la columna «Sucursal». El alta de clientes pide celular, DNI, nacimiento y sucursal; email y contraseña pasan a ser opcionales. Pendiente para la etapa de caja: parámetro de caja separada por sucursal.
- 2026-12-14: Contratos (`membership_contracts`): cada abono asignado guarda sus condiciones. Una renovación anticipada queda `upcoming` con sus propias clases y empieza sola al vencer el actual; se anula con `DELETE /api/v1/admin/members/<id>/contracts/<contract_id>`. Congelar y reactivar pasan al admin (`POST /api/v1/admin/members/<id>/freeze` y `/reactivate`), los endpoints `/api/billing/subscription/*` devuelven 403, y `POST /api/invoices/<id>/retry-payment` es solo para el admin del gimnasio.
- 2026-12-14: Reglas de reserva (`booking_rules.py`): se valida la fecha de la clase contra la vigencia del abono, no se reservan clases empezadas, el cupo suma ambas tablas de reservas con bloqueo de fila, y la lista de espera descuenta la clase al confirmar y saltea a quien no puede reservar. Las horas se comparan en hora local (`GYM_TIMEZONE`, por defecto `America/Argentina/Buenos_Aires`).
- 2026-12-08: Tipos de abono por gimnasio (`membership_types`): nombre, precio, duración en días/semanas/meses y clases por período (vacío = libre). Sección admin «Abonos» y endpoints `GET/POST /api/v1/admin/membership-types`, `PATCH/DELETE /api/v1/admin/membership-types/<id>` (no se elimina un tipo con socios: se desactiva). La ficha asigna o renueva con `POST /api/v1/admin/members/<id>/membership`, que fija período (inclusivo), estado y créditos. Con abono libre vigente, reservar no consume créditos (`user_has_unlimited_classes`). La importación vincula la columna «abono» al tipo con ese nombre. `/api/plans` y la preferencia de MercadoPago siguen con los planes fijos hasta la etapa de cobros.
- 2026-12-08: Ficha del socio para el admin (`GET/PATCH /api/v1/admin/members/<id>`, `POST .../password`): datos personales, certificado médico, notas y acceso a la app (`users.app_access_enabled`). `require_admin_or_403()` exige gimnasio configurado; socios de otro gimnasio devuelven 404.
- 2026-12-08: Importación de socios desde Excel/CSV con mapeo de columnas y vista previa (`POST /api/v1/admin/members/import/preview` y `/import`).
- 2026-03-30: Se establece workflow local-first: cambios en local y despliegues periódicos al servidor.
- 2026-03-30: Turnos reforzados: edición/eliminación de clases en admin, eliminación forzada con limpieza de reservas asociadas y cálculo de cupos/waitlist incluyendo reservas públicas.
- 2026-03-30: Turnos de socio unificados: `/api/schedules` ahora consolida `Schedule` legacy + `ClassBooking` + `PublicClassBooking` sin duplicados por sesión.
- 2026-03-30: Multi-tenant reforzado en admin/registro/facturación: usuarios/dashboard/invoices filtrados por gimnasio, registro exige gimnasio, endpoint público `GET /api/auth/gyms`, y select de gimnasio en registro y facturación.
- 2026-03-30: UI admin actualizada: `Horarios` renombrado a `Configuración de clases`; copy de URL de reservas compatible con HTTP sin `navigator.clipboard`.
- 2026-03-30: Backend consolidado en `backend/main_api` y `backend/facturacion_api`; `docker/` queda como infraestructura.
- 2026-03-30: Frontend web migrado a DDD modular en `docker/html/app/` (Fase 2 de arquitectura frontend completada).
- 2026-03-30: Fase 0 implementada (timeouts frontend, errores consistentes, `correlation_id`, `/api/v1/health`).
- 2026-03-30: Fase 1 implementada (permisos admin/cliente, idempotencia en pagos/reservas, sesiones con cupos y waitlist, freeze/reactivate de suscripción).
- 2026-03-30: Reservas públicas conectadas a clases creadas en Administración > Configuración de clases.
