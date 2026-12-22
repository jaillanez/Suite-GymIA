# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`AGENTS.md` (root) and `backend/AGENT.md` hold the product vision and the target architecture. Read them before any large change. **The target stack they describe (FastAPI, Pydantic, Alembic, Next.js/TypeScript, a backend split per domain) is not what runs today.** The code that actually runs is described below. Follow the architecture principles from those files (multi-tenant isolation, idempotency, audit logs, nothing hardcoded or mocked, AI kept behind rules), and keep your changes in line with the code as it exists. Don't migrate the stack unless asked.

## Running locally

Everything runs through Docker Compose from `docker/`. The commit history keeps the setup compatible with docker-compose v1, so `docker-compose` works as well as `docker compose`.

```bash
cd docker
docker compose up -d --build          # db, api (container "GymIA"), api_facturacion, nginx
docker compose up -d --build api      # rebuild only the main API after backend edits
docker compose restart nginx          # fix for 404/502 after a rebuild
docker logs GymIA                     # main API logs
docker exec -it gymia_db psql -U gymia_user -d gymia
```

- The containers have no hot reload. Backend changes need a rebuild or restart of `api` or `api_facturacion`. The frontend (`docker/html`) is bind-mounted read-only into nginx, so a browser refresh picks up changes.
- Ports: nginx `http://localhost:4343`, main API directly on `:5001`, billing API directly on `:5002`, Postgres on `:5432`.
- Secrets (`MP_ACCESS_TOKEN`, `MP_PUBLIC_KEY`, `GEMINI_API_KEY`, `DB_PASSWORD`, `JWT_SECRET_KEY`) come from `docker/.env`. See `backend/main_api/.env.example`.
- Test logins: `admin@gymia.com` / `admin123` (or `321`) and `excelencia@gymia.com` / `Excelencia-159`.

### Local DB on this Mac: native Postgres, no Docker
On the developer's Mac the database lives in the native Homebrew Postgres (`postgresql@18`, port 5432), not in the `gymia_db` container. Never create or migrate tables via Docker there.
- DB `gymia`, owned by role `gymia_user`. The credentials are in `backend/main_api/.env` (gitignored).
- `DATABASE_URL` must use `postgresql+psycopg2://...`. The unpinned SQLAlchemy resolves to 2.1, which defaults to the `psycopg` v3 driver, and that driver is not installed.
- Python venv: `backend/main_api/.venv` (Python 3.13). It needs `psycopg2-binary>=2.9.10`, because the pinned 2.9.9 has no 3.13 wheel. It also needs `requests`, which `app.py` imports but `requirements.txt` doesn't list.
- **To run the whole suite: `scripts/local/run_local.sh`.** It checks Postgres and `.env`, creates the venv if missing and builds or updates the tables (`import app` runs `create_all()` + `ensure_schema_updates()`). It then starts the API on `API_PORT` (5001) and `scripts/local/dev_server.py` on `WEB_PORT` (4343). The dev server is a stdlib Python stand-in for `docker/nginx/nginx.conf`: it serves `docker/html`, proxies `/api` and `/uploads`, and routes `/<slug>` to `reservas.html`. If you change routing in `nginx.conf`, mirror it there and in `deploy/web/default.conf.template`. Ctrl+C stops both processes. The billing API (5002) is not started, because the frontend doesn't call it.
- The script targets macOS's bash 3.2 (no `wait -n`, and empty arrays need care under `set -u`).
- No users are seeded: create the first admin and gym yourself.

## Tests / validation

The repo has no linter config. Unit tests exist only for the pure modules. They use stdlib `unittest` and need no database:

```bash
cd backend/main_api
.venv/bin/python -m unittest discover -s tests -v                       # all
.venv/bin/python -m unittest tests.test_member_import.MappingTests -v   # a single class
```

Everything else is validated with bash smoke scripts that call the running stack with curl:

```bash
cd docker
BASE_URL=http://localhost:4343 ./smoke_phase0.sh   # health, login, main routes (also hits :5001/:5002 directly)
BASE_URL=http://localhost:4343 ./smoke_phase1.sh   # permissions, idempotency, slots/waitlist, freeze/reactivate
```

The scripts default to `BASE_URL=http://localhost` (port 80), but local nginx listens on 4343, so pass the URL explicitly. Credentials can be overridden with `SMOKE_EMAIL`/`SMOKE_PASSWORD` (phase 0) and `SMOKE_ADMIN_EMAIL`/`SMOKE_ADMIN_PASSWORD` (phase 1). Run both after backend or frontend changes.

## Architecture

### Request routing (`docker/nginx/nginx.conf`)
- `/api/facturacion/*` is rewritten to `/api/*` on `api_facturacion`. Every other `/api/*` request goes to the main `api`.
- `/uploads/*` is rewritten to `/api/uploads/*` on the main API (gym logos, stored in the `uploads_data` volume).
- `/reservas` and any single path segment `/<slug>` serve `reservas.html`. This is how per-gym public booking pages work: the slug is `gym_settings.gym_subdomain`. `/facturacion/` serves `facturacion.html`, and everything else falls back to `index.html`.
- A new top-level static page with a one-segment path will be caught by the `/<slug>` rule unless it has an extension or its own `location`.

### Backend: two Flask monoliths (single file each)
- `backend/main_api/app.py` (~3k lines): every SQLAlchemy model, helper and route for auth, profile, routines/workouts/progress, schedules, class sessions, admin, billing (freeze/reactivate, MercadoPago preference and webhook), the GymIA chat (Gemini over REST, `gemini-2.5-flash`), support conversations and gym settings/branding. It runs under gunicorn (4 workers) in the container.
- `backend/facturacion_api/app.py`: a separate, smaller MercadoPago billing service (plans, invoices, subscriptions, card token, process payment, webhook). It uses the same Postgres database.
- **Schema management has no Alembic.** At import time, `db.create_all()` runs, then `ensure_schema_updates()`, which applies idempotent raw `ALTER TABLE ... ADD COLUMN` statements. To add a column to an existing table, add the model field *and* a guarded `ALTER TABLE` in `ensure_schema_updates()`. Otherwise existing databases will not get the column.
- Cross-cutting helpers in `app.py` to reuse rather than reimplement:
  - `build_error_response` (structured errors)
  - the `before_request`/`after_request` hooks (`correlation_id`)
  - `replay_idempotent_response`/`store_idempotent_response` (the `Idempotency-Key` header, stored in `IdempotencyRequest`)
  - `create_audit_log`
  - `require_admin_or_403`/`get_role_or_403`
  - `get_gym_settings_for_user`/`get_gym_settings_for_subdomain` (tenant resolution)
- **Multi-tenancy:** the tenant is a `GymSettings` row. Admins own it through `gym_settings.admin_id`, and members belong to it through `users.gym_settings_id`. Admin, dashboard, invoice and class queries must filter by the caller's gym. `require_admin_or_403()` rejects admins without a gym (`gym_not_configured`), so old `if gym_settings:` / `if admin_gym and ...` filters can't fall through to "all gyms". Only creating your own gym settings and uploading its logo pass `require_gym=False`. For per-member admin endpoints, return 404 (not 403) for members of another gym so their existence isn't revealed. See `_get_member_for_admin`. Public endpoints (`/api/gym/public/<subdomain>`, `/api/gym/classes`, `/api/auth/gyms`) resolve the gym by subdomain.
- **Scheduling model:** `ClassSession` holds sessions with capacity, generated from a `ClassRecurrenceRule` by `materialize_recurring_class_sessions`. Members book with `ClassBooking`, and the public booking page uses `PublicClassBooking`. Both count toward capacity and the waitlist (`promote_next_waitlist_for_session`). Member bookings consume or refund `users.class_credits`. `class_sessions.starts_at` is naive gym-local time: compare it with `local_now()` from `booking_rules.py`, never `datetime.utcnow()`. The contract in force lives in `users.plan_*`/`users.class_credits*`; early renewals wait in `membership_contracts` (`upcoming`) and `start_due_contracts` promotes them. Change the plan end through `move_plan_end`, and store `credit_source` on bookings so refunds reach the right contract. Gyms may have branches (`branches`, `branch_id` on users, sessions and rules; none means the feature is off): filter member-facing class lists with `visible_branch_filter` and check `get_branch_error` before booking. Both booking paths must check `get_booking_error(user, class_date)` and count seats with `confirmed_bookings_count`. A member can be in either booking table (the gym books through `ClassBooking`, the student page through `PublicClassBooking`): look bookings up with `find_session_booking`. Lock the session first and the user second (`lock_for_booking`), and remove a whole class through `release_session_bookings` so credits are refunded. A suspended date of a weekly series stays as an inactive row, otherwise `materialize_recurring_class_sessions` would recreate it. Instructor profiles (`instructors`, `instructors.py` with tests) are matched to `class_sessions.instructor` by `name_key` (no FK, the class keeps the free-text name); placeholders like «A confirmar» never get a profile. «Primera visita» answers (`member_intakes`, rules in `intake.py` with tests) are health data: only the member and her gym see them, through `/api/me/intake` and `/api/v1/admin/members/<id>/intake`; keep them out of the member detail payload and the assistant tools. The morning summary (`build_morning_summary` + `morning.py`) feeds both the panel card and the 7:30 push from `notify_worker`; the push text must never carry names or health data. Drifting students (`collect_drifting` + `drift.py` with tests) come from both booking tables (public bookings matched by email); contacts are `member_followups` rows, and the suggested WhatsApp text never mentions absences or health. Birthday greetings reuse `member_followups` with `kind='birthday'` (`collect_birthdays` + `birthdays.py`); always filter followups by `kind`. Progress photos (`progress_checks`, `progress.py` with tests) are sensitive: they live in `UPLOAD_FOLDER/private/progress`, are served only through the authenticated `/api/me/progress/<id>/photo` (and the admin route when `users.progress_shared`), never via `/uploads`, never to the assistant; push texts carry no photos or answers. While `users.password_by_staff` is set (the studio chose her password: `set_member_password` or create with password), every `/api/me/progress*` endpoint answers 403 `own_password_required` until she changes it herself, so staff can't log in as her to see private photos; uploads are size- and pixel-capped before decoding. Studio holidays (`studio_holidays`, `holidays.py` with tests; optional `branch_id`) are skipped by the materializer; `apply_holiday` suspends existing classes and stamps `class_sessions.holiday_id` so deleting the holiday reactivates exactly those. `GET /api/schedules` merges the legacy `Schedule` rows with both booking tables and removes duplicates per session. Keep that merge consistent when you touch any of the three.
- **Payments and cash:** money moves only through `payments` rows, created with `add_payment` (it locks the gym row and refuses days whose cash is closed in `cash_closures`). Never delete a payment: void it with a reason. With `gym_settings.cash_per_branch` each branch has its own cash (`cash_scope`). Pure rules (amount parsing in Argentine format, daily totals, WhatsApp numbers) live in `payments.py`, with tests. Contract balances come from `contracts_paid`.
- Flask route order matters: `/uploads/<filename>` and the `/api/...` routes must be registered before the catch-all `/<subdomain>`.
- Endpoint versioning is mixed: newer endpoints live under `/api/v1/...` (for example `/api/v1/operations/class-sessions` and `/api/v1/admin/...`) and older ones under `/api/...`. The frontend consumes both, so don't break existing contracts.

### Frontend: vanilla ES modules, organized by domain (`docker/html/app/`)
- The HTML pages (`index.html` login, `Menu.html` dashboard, `reservas.html` public bookings, `facturacion.html`) contain no business logic. Each one loads a single `<script type="module">` entry point, for example `app/bootstrap/menu-bootstrap.js`.
- The dashboard is built from three pieces:
  - `shell/menu-definition.js`: a declarative menu that filters items by role.
  - `router/dashboard-router.js`: section routing.
  - `domains/<context>/...` modules: the section implementations.

  `shell/window-actions.js` exposes the functions that legacy `onclick` handlers call.
- Roles are `'admin'`, `'recepcion'` (gym staff) and `'cliente'`. Backend endpoints open to staff with `require_admin_or_403(allow_staff=True)`; a staff member with `branch_id` only sees that branch (`staff_branch_id`/`staff_sees_branch`), and the frontend reads the logged user from `core/auth/current-user.js`. Page access lives in `core/auth/authorization.js` (`PAGE_ACCESS_RULES`). Add new pages there and to `AppPageId` in `core/contracts/types.js`.
- All HTTP calls go through `infrastructure/http/api-client.js`, which handles timeouts, error normalization and the expired-session redirect. The JWT is stored in `localStorage` under `gymia_token`.
- Passkey login («Ingresar con huella», `passkeys.py` + `/api/auth/passkeys/*`, library `webauthn`): the RP ID is the request `Host` (nginx and `dev_server.py` forward it) unless `WEBAUTHN_RP_ID`/`WEBAUTHN_ORIGINS` are set; challenges live in `webauthn_challenges` (single use, 5 min, capped per IP) so it works across gunicorn workers. `revoke_sessions` also deletes the user's passkeys. The browser keeps only credential ids (`gymia_passkey_ids`) to show the login button.
- Sessions: issue tokens only with `issue_token(user)` (it embeds `tv` = `users.token_version` and the per-role lifetime from `auth_rules.py`); call `revoke_sessions(user)` whenever a password changes or access is removed. `token_in_blocklist_loader` rejects tokens whose `tv` is stale. Login accepts email or DNI (`identifier` + optional `subdomain`) and is rate-limited through `login_attempts`.
- Panel assistant («Pedile a Alma», `assistant.py` + `/api/v1/admin/assistant/*`): DeepSeek with tool calling. Read tools and the confirmed actions call the panel's own endpoints through `_assistant_api` (an internal `test_client` request with the caller's token), so a new capability must go through an endpoint, not direct DB writes. Write tools only create an `assistant_actions` proposal; it runs on `/confirm`. Add a tool in `assistant.py` (schema), `_assistant_read` or `_assistant_prepare` (app.py) and a test.
- WhatsApp reminders: `notify_worker.py` (docker service `notifier`, also started by `run_local.sh`) calls `send_expiry_reminders`, which claims each reminder with a unique `whatsapp_notifications` row (user, kind, plan end) before calling Meta, so it is safe to run concurrently. Pure rules live in `whatsapp.py` (tests). `WHATSAPP_API_BASE`/`WHATSAPP_GRAPH_VERSION` env vars point the Cloud API elsewhere (e.g. a local fake for tests). Never return or log `whatsapp_settings.access_token`.
- **Server deploy:** `deploy/` runs the suite on the shared VPS (with suite-turnos and suite-notarial) as Docker project `suite-gymia`, behind the shared suite-turnos Caddy (`agregar-a-caddy.sh`); update with `cd /opt/suite-gymia && ./deploy/deploy.sh` (pulls main). Claude cannot SSH there: give Jorge complete commands, no placeholders. `deploy/web/default.conf.template` mirrors `docker/nginx/nginx.conf` routing, so change both. First admin: `admin_cli.py create-admin`. The gym chose not to pay for the WhatsApp Business API, so the `notifier` is not deployed.
- The public booking page is the installable app (PWA): per-gym manifest from the API, `/sw.js` at the web root (network first, never caches `/api/`). The «Instalar app» button and iPhone hint are off for now (the gym decided not to push installing); the manifest and service worker stay because notifications need them. «Mi cuenta» (`GET /api/me/account`) shows the member plan, paid classes left, contract balance, payments and a WhatsApp renewal request (no online payment yet); the booking response carries `credits_left`/`last_paid_class` (`recovery.is_last_paid_class`). HTTPS for production is enabled with `scripts/server/enable_https.sh`, which derives `nginx.https.conf` from `nginx.conf`: keep `listen 80; server_name localhost;` and a single `server {` block in `nginx.conf` or update `scripts/server/nginx_https_conf.py`.
- Rendering is mostly template strings assigned to `innerHTML`. Wrap every value that comes from the server or the user in `escapeHtml` from `core/security/html.js` (text and quoted attributes alike). Don't escape values set via `textContent`, `confirm()` or `prompt()`. Public registration lets anyone store arbitrary names that admins later view.
- Domains talk to each other through `infrastructure/events/event-bus.js` with event names from `core/events/event-types.js`. Don't import across domains. DTOs are JSDoc typedefs in `core/contracts/types.js`.
- The product is branded **Alma** (formerly GymIA). The user-visible name lives only in `app/core/brand.js` (frontend; mark static HTML text with `data-brand="<key>"` and call `applyBrand`) and `backend/main_api/brand.py`. Logos are SVGs in `docker/html/assets/brand/`; PNG icons in `assets/icons/` are rendered from them. Internal names stay `gymia` (API routes, localStorage keys, DB, containers): renaming them would log everyone out or break the deploy.
- Mobile: under 768px the sidebar becomes a drawer opened from «Más» in the bottom bar. The bar's tabs per role live in `MOBILE_TABS` (`shell/menu-definition.js`); the router calls `markActiveTab`. Keep admin layouts free of fixed widths so they don't overflow on a phone.
- Attendance is `attended` (null = not marked) on both booking tables, set only on started sessions through the `.../attendance` endpoint; the Resumen absence KPI counts only marked bookings. Class reminders («Avisos», `reminders.js`) are manual wa.me links; which ones were sent lives only in the browser's localStorage.
- App notifications (Web Push): call `queue_push(user_ids, message, url, tag)` inside a request; `flush_push_queue` (after_request) sends them in a thread only if the response is < 400, so a slow push never blocks or breaks the operation. Outside a request (worker) use `send_push_now`. Claim one-time notices with `claim_notice(user, kind, ref)` (`push_notices`, unique). Freeing a seat goes through `notify_spot_freed(session, promoted, freed_by)`; message texts and ranking live in `recovery.py` (tests). VAPID keys must be P-256 (the Web Push standard allows nothing else). Subscriptions are accepted and sent only to the browser push services in `push.PUSH_HOSTS`/`PUSH_HOST_SUFFIXES`, without redirects (blocks SSRF via a forged endpoint); a new browser vendor needs its host added there. A subscription row is per (user, endpoint) and never moves between accounts; registering with the same keys (same browser) removes the other accounts' rows for that endpoint.
- Both nginx configs send `Cache-Control: no-cache` for HTML/JS/CSS through a `map $uri $page_cache_control`, so a deploy shows up without clearing the browser cache. Keep it when editing either config.
- Default brand colors: teal `#1a5f66` and orange `#e68a00`.

### Stale duplicates
`Menu.html`, `index.html.html`, `style.css` and the images at the repo root and directly under `docker/` (outside `docker/html/`) are leftover copies that nginx does not serve. Edit `docker/html/` for the frontend, and edit only `backend/main_api` and `backend/facturacion_api` for the backend.

## Workflow notes
- Work local-first: implement and validate locally (smokes), then deploy to the server in batches.
- `docs/ROADMAP_FASES.md` tracks phased work. Phases 0 and 1 are done, and Phase 2 and later (CRM, rewards, nutrition, command center, IoT) are pending. `docs/API.md` and `docs/DATABASE.md` contain reference docs.
- When you change behavior covered there, update the changelog and the status lists in `AGENTS.md`, which the project keeps current.
