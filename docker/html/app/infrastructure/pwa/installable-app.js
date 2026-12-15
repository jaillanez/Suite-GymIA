/**
 * Convierte la página de reservas del gimnasio en una app instalable: manifest propio del gimnasio,
 * service worker y botón «Instalar app» (en iPhone, la explicación de cómo agregarla a inicio).
 */

const DISMISS_KEY = "gymia_install_hint_dismissed";

function isStandalone() {
  return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
}

function isIos() {
  return /iphone|ipad|ipod/i.test(window.navigator.userAgent)
    || (window.navigator.platform === "MacIntel" && window.navigator.maxTouchPoints > 1);
}

function setMeta(name, content) {
  let meta = document.querySelector(`meta[name="${name}"]`);
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = name;
    document.head.appendChild(meta);
  }
  meta.content = content;
}

/**
 * @param {{ subdomain: string, gymName?: string, themeColor?: string,
 *           installButton?: HTMLElement|null, iosHint?: HTMLElement|null }} options
 */
export function setupInstallableApp({ subdomain, gymName, themeColor, installButton, iosHint }) {
  if (!subdomain) return;

  const manifest = document.getElementById("app-manifest");
  if (manifest) manifest.href = `/api/gym/public/${encodeURIComponent(subdomain)}/manifest.webmanifest`;
  if (/^#[0-9a-f]{6}$/i.test(themeColor || "")) setMeta("theme-color", themeColor);
  if (gymName) setMeta("apple-mobile-web-app-title", gymName);

  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  if (isStandalone()) return;

  let deferredPrompt = null;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredPrompt = event;
    if (installButton) installButton.hidden = false;
  });
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    if (installButton) installButton.hidden = true;
  });
  installButton?.addEventListener("click", async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice.catch(() => null);
    deferredPrompt = null;
    installButton.hidden = true;
  });

  // Safari no ofrece el botón: se explica el camino una vez, hasta que la persona lo cierre.
  if (iosHint && isIos() && localStorage.getItem(DISMISS_KEY) !== "1") {
    iosHint.hidden = false;
    iosHint.querySelector("[data-dismiss]")?.addEventListener("click", () => {
      localStorage.setItem(DISMISS_KEY, "1");
      iosHint.hidden = true;
    });
  }
}
