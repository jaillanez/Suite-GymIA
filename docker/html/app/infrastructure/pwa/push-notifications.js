/**
 * Notificaciones de la app instalada (Web Push): lugar libre, lista de espera y clases por usar.
 * Gratis y sin WhatsApp. En iPhone solo funcionan con la app agregada a la pantalla de inicio (iOS 16.4+).
 */
import { getToken } from "../../core/auth/session.js";

function isStandalone() {
  return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
}

function isIos() {
  return /iphone|ipad|ipod/i.test(window.navigator.userAgent)
    || (window.navigator.platform === "MacIntel" && window.navigator.maxTouchPoints > 1);
}

function base64UrlToBytes(value) {
  const padded = (value + "=".repeat((4 - (value.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
}

/** "ok" | "ios-install" (iPhone sin instalar) | "denied" (la persona las bloqueó) | "unsupported" */
export function pushSupport() {
  const supported = window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!supported) return isIos() && !isStandalone() ? "ios-install" : "unsupported";
  if (Notification.permission === "denied") return "denied";
  return "ok";
}

async function currentSubscription() {
  const registration = await navigator.serviceWorker.getRegistration("/");
  return registration ? registration.pushManager.getSubscription() : null;
}

async function saveSubscription(subscription) {
  const response = await fetch("/api/push/subscriptions", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
    body: JSON.stringify(subscription.toJSON()),
  });
  if (!response.ok) throw new Error("No se pudo guardar la suscripción");
}

/** True si este celular ya recibe avisos. Si los tiene, vuelve a asociarlos a la cuenta que inició sesión. */
export async function pushEnabled() {
  if (pushSupport() !== "ok" || Notification.permission !== "granted") return false;
  const subscription = await currentSubscription().catch(() => null);
  if (!subscription) return false;
  await saveSubscription(subscription).catch(() => null);
  return true;
}

/** Pide el permiso y suscribe este celular. Devuelve true si quedaron activados. */
export async function enablePush() {
  if (pushSupport() !== "ok") return false;
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return false;
  const registration = (await navigator.serviceWorker.getRegistration("/")) || (await navigator.serviceWorker.register("/sw.js"));
  await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  if (!subscription) {
    const response = await fetch("/api/push/key");
    const { public_key: publicKey } = await response.json();
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: base64UrlToBytes(publicKey),
    });
  }
  await saveSubscription(subscription);
  return true;
}

/** Al cerrar sesión: este celular deja de recibir los avisos de esa cuenta. */
export async function disablePushForAccount(token) {
  const subscription = await currentSubscription().catch(() => null);
  if (!subscription || !token) return;
  await fetch("/api/push/subscriptions", {
    method: "DELETE",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ endpoint: subscription.endpoint }),
  }).catch(() => null);
}
