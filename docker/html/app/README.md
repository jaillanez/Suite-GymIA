# Frontend Domain Structure (Phase 2)

Esta carpeta organiza el frontend por dominio para reducir acoplamiento entre pantallas.

## Estructura

- `router/`:
  - Router del dashboard y secciones (`dashboard-router.js`)
- `shell/`:
  - Construccion del menu lateral (`menu-shell.js`)
  - Definicion declarativa del menu (`menu-definition.js`)
  - Registro de acciones globales para HTML legacy (`window-actions.js`)
- `bootstrap/`:
  - Punto de entrada de menu (`menu-bootstrap.js`)
- `core/`:
  - Sesion y autenticacion (`core/auth/session.js`)
  - Autorizacion por pagina (`core/auth/authorization.js`)
  - Contratos de datos en JSDoc (`core/contracts/types.js`)
  - Eventos de aplicacion (`core/events/event-types.js`)
- `infrastructure/`:
  - Cliente HTTP (`infrastructure/http/api-client.js`)
  - Event bus (`infrastructure/events/event-bus.js`)
- `domains/core/auth/`:
  - Login y registro (`login-page.js`)
  - Contexto de usuario y sesion de menu (`user-context.js`)
- `domains/operations/bookings/`:
  - Reservas publicas (`public-bookings-page.js`)
- `domains/billing/payments/`:
  - Flujo de pago en facturacion (`facturacion-page.js`)
- `domains/core/tenant/`:
  - Sidebar y branding del gimnasio (`gym-sidebar.js`)
  - Configuracion del gimnasio y branding público (`gym-config-section.js`)
- `domains/core/profile/`:
  - Perfil del miembro (`profile-section.js`)
- `domains/training/member/`:
  - Dashboard, rutinas, turnos, progreso y QR (`training-sections.js`)
- `domains/billing/member/`:
  - Facturacion del miembro (`billing-section.js`)
- `domains/engagement/gymia-chat/`:
  - Chat conversacional GymIA (`chat-service.js`)
- `domains/admin/management/`:
  - Paneles administrativos (`admin-panels.js`)
- `domains/training/dashboard/`:
  - Shell de dashboard de miembro (`member-dashboard-page.js`)

## Objetivo de la fase

1. Sacar logica de negocio de scripts inline HTML.
2. Separar responsabilidades por contexto de dominio.
3. Compartir infraestructura comun (API + sesion) entre dominios.

## Estado

Fase 0 aplicada:

1. Cliente HTTP con timeout y normalización de errores (`api-client.js`).
2. Manejo de sesión vencida centralizado en infraestructura HTTP.
3. Backend con `correlation_id` por request y payload de error consistente en rutas API.
4. Health checks versionados: `/api/health` y `/api/v1/health`.

Fase 1 completada:

1. Paginas clave (`index.html`, `reservas.html`, `facturacion.html`, `Menu.html`) sin scripts inline de negocio.
2. Dashboard desacoplado en shell + router + modulos por dominio.
3. Bootstrap de entrada separado del wiring de dominio.

Fase 2 completada:

1. Permisos centralizados por pagina (`authorization.js`) y aplicados en router/menu.
2. Menu declarativo por dominio (`menu-definition.js`) con visibilidad por rol.
3. Event-driven UI con `event-bus.js` y eventos tipados (`event-types.js`).
4. Contratos de datos base en JSDoc (`core/contracts/types.js`) para consumo por dominios.
5. Wiring del dashboard reducido a composicion de handlers por dominio.
6. Topbar con titulo dinamico por vista (`topbar-controller.js`) y centro de notificaciones en tiempo real (`notifications-center.js`).
7. Acciones rapidas para GymIA Chat desde UI (`sendQuickToGymIA`).
