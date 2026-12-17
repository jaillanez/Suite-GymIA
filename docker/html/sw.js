// Service worker de la app instalable. Siempre pide la red primero (nunca muestra una versión vieja
// si hay conexión) y guarda una copia para abrir la app sin señal. La API no se guarda nunca.
const CACHE = "gymia-app-v2";
const OFFLINE_PAGE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE_PAGE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin
      || url.pathname.startsWith("/api/") || url.pathname.startsWith("/uploads/")) {
    return;
  }
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      })
      .catch(async () => (await caches.match(request))
        || (request.mode === "navigate" ? caches.match(OFFLINE_PAGE) : Response.error())),
  );
});

// Notificaciones de la app (lugar libre, lista de espera, clases por usar). Al tocarla abre la página indicada.
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (_error) {
    data = { title: "Alma", body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(self.registration.showNotification(data.title || "Alma", {
    body: data.body || "",
    icon: "/assets/icons/icon-192.png",
    badge: "/assets/icons/favicon-32.png",
    tag: data.tag || undefined,
    data: { url: data.url || "/" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // Solo abre páginas de este mismo sitio, aunque la notificación traiga otra dirección.
  let target = `${self.location.origin}/`;
  try {
    const url = new URL(event.notification.data?.url || "/", self.location.origin);
    if (url.origin === self.location.origin) target = url.href;
  } catch (_error) { /* dirección inválida: abre el inicio */ }
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const open = windows.find((client) => client.url.startsWith(self.location.origin));
    if (open) {
      await open.navigate(target).catch(() => null);
      return open.focus();
    }
    return self.clients.openWindow(target);
  })());
});
