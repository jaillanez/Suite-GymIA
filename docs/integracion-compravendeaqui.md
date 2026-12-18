# Integración: tarjeta de publicidad de CompraVendeAquí en Alma

Instrucciones para el agente que trabaja en el repo `Suite_CompraVendeAqui` (FastAPI + SQLAlchemy + Alembic,
API en `/api/v1`, producción en `https://compravendeaqui.com.ar`, VPS compartido, stack en `/opt/compravendeaqui`).

## Qué se quiere

La página de reservas de cada estudio en Alma (`https://alma.net.ar/<estudio>`) muestra, debajo de la tarjeta
«Tu próxima clase», una tarjeta de publicidad con **un producto al azar de CompraVendeAquí**: foto chica, título,
descripción corta y precio. Toda la tarjeta es un link. Al tocarlo, la persona va a la página de compra del
producto, y **CompraVendeAquí registra el clic** con su origen (Alma y qué estudio).

Alma ya tiene hecha su parte (`GET /api/promo/card` en Alma + la tarjeta). Si CompraVendeAquí no responde o
no devuelve productos, Alma oculta la tarjeta. Falta construir lo de abajo en CompraVendeAquí.

## Cómo encaja (no hace falta CORS)

1. **El servidor de Alma** (no el navegador) pide cada 10 minutos una tanda de productos:
   `GET https://compravendeaqui.com.ar/api/v1/promo/feed?src=alma`. Alma elige uno al azar por cada visita.
   Alma no manda datos de las alumnas.
2. **El navegador** muestra la foto (`image_url`) y, al tocar, abre `click_url` en una pestaña nueva. Es una
   navegación normal (GET), así que no pasa por CORS ni por `OriginCheckMiddleware`.
3. `click_url` apunta a un endpoint de CompraVendeAquí que **registra el clic y redirige (302)** a la página del
   producto. Alma le agrega `&gym=<slug del estudio>&lugar=reservas`.

## A construir en CompraVendeAquí

### 1. `GET /api/v1/promo/feed` (público, sin login)

- Parámetros:
  - `src` (obligatorio): debe estar en una lista permitida configurable, `PROMO_SOURCES=alma`. Si no está → 404.
  - `limit` (opcional): por defecto 20, máximo 30.
- Elige publicaciones al azar entre las visibles. Reusar `visible_listing_filter()` de
  `backend/app/services/search.py`.
- Solo entran las que tienen **precio y foto principal**. Opcional: dar prioridad a las que tienen
  `is_featured` y `featured_until` vigente.
- Guardar la tanda en Redis unos 5 minutos (mismo patrón que las sugerencias de búsqueda). Limitar a unas 120
  consultas por hora por IP con `core/ratelimit.enforce`.
- Respuesta (el nombre de cada campo importa, Alma los lee así):

```json
{
  "items": [
    {
      "id": "8f0c…uuid",
      "title": "Colchoneta de pilates 10 mm",
      "description": "Nueva, con bolso de transporte…",
      "price": 28500.0,
      "currency": "ARS",
      "image_url": "https://compravendeaqui.com.ar/media/…/thumb.webp",
      "click_url": "https://compravendeaqui.com.ar/api/v1/promo/click/8f0c…uuid?src=alma"
    }
  ]
}
```

- Reglas de cada campo:
  - `title`: hasta 80 caracteres.
  - `description`: texto plano de hasta 140 caracteres (cortar la descripción, sin HTML).
  - `currency`: `ARS` o `USD`.
  - `image_url`: la `thumb_url` de la foto principal, URL absoluta https (ya la arma `storage.public_url()`).
  - `click_url`: siempre con `PUBLIC_SITE_URL` como base.
- Alma solo acepta `image_url` y `click_url` https de `compravendeaqui.com.ar` o `www.compravendeaqui.com.ar`.
  Un producto con otra URL se descarta.

### 2. `GET /api/v1/promo/click/{listing_id}` (público): registra y redirige

- Parámetros:
  - `src`: obligatorio y de la lista permitida.
  - `gym`: opcional, `^[A-Za-z0-9_-]{1,64}$`.
  - `lugar`: opcional, `^[a-z_]{1,32}$`.

  Un valor que no cumple se guarda vacío, sin cortar la redirección.
- Guarda una fila en una tabla nueva `promo_clicks`, con migración Alembic:
  - `id`
  - `listing_id` (FK a `listings`)
  - `source`, `gym`, `placement`
  - `visitor_hash`: sha256 de IP + una sal del `.env`. **No guardar la IP cruda.**
  - `user_agent`: cortado a 255
  - `created_at`

  Índices por `created_at`, por `listing_id` y por `(source, gym)`.
- Sin duplicados: el mismo visitante y producto cuenta una vez cada 30 minutos (Redis `SET NX`, como
  `contact:`). La redirección se hace igual.
- Límite de clics por IP (por ejemplo 120 por hora). Si se pasa, redirige sin registrar.
- Redirige con **302** a `public_url(listing)` + `?utm_source=alma&utm_medium=tarjeta&utm_campaign=<gym>`.
  Si la publicación ya no está visible, redirige a la página principal con los mismos utm.
- **Nunca** redirigir a una URL que venga en los parámetros: solo a páginas propias armadas con
  `PUBLIC_SITE_URL` (para que no sea una redirección abierta).
- Opcional: sumar también a `listings.views_count` cuando llegue a la página (eso ya lo hace `ViewPing`).

### 3. Ver los clics (panel de administración)

- `GET /api/v1/admin/promo/stats?desde=YYYY-MM-DD&hasta=YYYY-MM-DD` (solo admin). Devuelve:
  - clics por día
  - clics por origen y por estudio (`gym`)
  - las publicaciones más clickeadas, con título y link
- Si el panel tiene sección de métricas, agregar una tabla simple «Clics desde Alma».

### 4. Pruebas y despliegue

- Pruebas del feed:
  - solo publicaciones visibles, con precio y foto
  - forma exacta de la respuesta
  - `src` no permitido → 404
- Pruebas del clic:
  - registra una fila, sin la IP cruda
  - no duplica dentro de los 30 minutos
  - redirige al producto con los utm
  - publicación no visible → página principal
  - parámetros raros → no rompe
- Agregar al `.env` de producción las variables nuevas: `PROMO_SOURCES=alma` y la sal del hash. Recordar que
  `deploy.sh` genera `/opt/compravendeaqui/.env`.
- **No hace falta tocar CORS** ni el gateway: `/api/*` ya va a la API.
- Para comprobar después del deploy:

```bash
curl -s 'https://compravendeaqui.com.ar/api/v1/promo/feed?src=alma' | head -c 600
curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' \
  'https://compravendeaqui.com.ar/api/v1/promo/click/<id>?src=alma&gym=lgpilates&lugar=reservas'
```

  La segunda debe dar `302` hacia la página del producto con los `utm_*`.

## Lado Alma (ya hecho, como referencia)

- `backend/main_api/promo.py`: validación de lo que llega, con pruebas en `tests/test_promo.py`.
- `GET /api/promo/card` en `app.py`: trae la tanda con 3 segundos de espera como máximo y la guarda 10 minutos
  por proceso. Si falla, reintenta a los 2 minutos.
- Variables del servidor de Alma, en `deploy/.env.server`:
  - `PROMO_FEED_URL`: por defecto la URL del feed de arriba. Con `off` se apaga la tarjeta.
  - `PROMO_ALLOWED_HOSTS`: dominios aceptados para fotos y links.
