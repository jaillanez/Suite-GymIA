/**
 * Ingreso con huella, cara, patrón o PIN del celular (llaves de acceso / WebAuthn).
 * El navegador guarda solo los ids de las llaves activadas en este dispositivo (sin datos de la persona),
 * para mostrar el botón «Ingresar con huella» y pedirle al celular la llave correcta.
 */
import { apiCall, apiPublicCall } from "../http/api-client.js";

const IDS_KEY = "gymia_passkey_ids";
const DISMISS_KEY = "gymia_passkey_card_dismissed";

function toBytes(base64url) {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(base64 + "=".repeat((4 - (base64.length % 4)) % 4));
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function toBase64url(buffer) {
  let binary = "";
  new Uint8Array(buffer).forEach((byte) => { binary += String.fromCharCode(byte); });
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function rememberedIds() {
  try {
    const ids = JSON.parse(localStorage.getItem(IDS_KEY) || "[]");
    return Array.isArray(ids) ? ids.filter((id) => typeof id === "string") : [];
  } catch (_error) {
    return [];
  }
}

function saveIds(ids) {
  if (ids.length) localStorage.setItem(IDS_KEY, JSON.stringify(ids.slice(0, 5)));
  else localStorage.removeItem(IDS_KEY);
}

/** Ids de las llaves activadas en este dispositivo. */
export function passkeyIdsHere() {
  return rememberedIds();
}

export function forgetPasskey(credentialId) {
  saveIds(credentialId ? rememberedIds().filter((id) => id !== credentialId) : []);
}

/** El navegador sabe usar llaves de acceso (https o localhost). */
export function passkeySupported() {
  return Boolean(window.PublicKeyCredential && window.isSecureContext && navigator.credentials);
}

/** Este celular o compu tiene huella, cara, patrón o PIN para usar. */
export async function passkeyAvailableHere() {
  if (!passkeySupported()) return false;
  try {
    return await window.PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
  } catch (_error) {
    return false;
  }
}

/** Ya se activó la huella en este dispositivo (para mostrar el botón en el ingreso). */
export function hasPasskeyHere() {
  return passkeySupported() && rememberedIds().length > 0;
}

export function passkeyCardDismissed() {
  return localStorage.getItem(DISMISS_KEY) === "1";
}

export function dismissPasskeyCard() {
  localStorage.setItem(DISMISS_KEY, "1");
}

/**
 * Activa la huella en este dispositivo. Requiere la sesión abierta.
 * Devuelve true si quedó activada, false si la persona canceló; con un error del servidor, lanza su mensaje.
 */
export async function registerPasskey() {
  const start = await apiCall("/auth/passkeys/register/options", { method: "POST" });
  if (!start?.options) throw new Error(start?.error || "No se pudo activar la huella");
  const { challenge_id: challengeId, options } = start;
  const publicKey = {
    ...options,
    challenge: toBytes(options.challenge),
    user: { ...options.user, id: toBytes(options.user.id) },
    excludeCredentials: (options.excludeCredentials || []).map((c) => ({ ...c, id: toBytes(c.id) })),
  };
  let credential;
  try {
    credential = await navigator.credentials.create({ publicKey });
  } catch (error) {
    if (error?.name === "InvalidStateError") throw new Error("Este dispositivo ya tiene la huella activada");
    return false; // Canceló o no apoyó el dedo a tiempo.
  }
  if (!credential) return false;
  const response = credential.response;
  const result = await apiCall("/auth/passkeys/register/verify", {
    method: "POST",
    body: JSON.stringify({
      challenge_id: challengeId,
      credential: {
        id: credential.id,
        rawId: toBase64url(credential.rawId),
        type: credential.type,
        authenticatorAttachment: credential.authenticatorAttachment || undefined,
        clientExtensionResults: credential.getClientExtensionResults?.() || {},
        response: {
          clientDataJSON: toBase64url(response.clientDataJSON),
          attestationObject: toBase64url(response.attestationObject),
          transports: response.getTransports?.() || [],
        },
      },
    }),
  });
  if (result?.credential_id) {
    saveIds([result.credential_id, ...rememberedIds().filter((id) => id !== result.credential_id)]);
    return true;
  }
  throw new Error(result?.error || "No se pudo activar la huella");
}

/**
 * Pide la huella y entra. Devuelve { token } o { error }. Si la llave ya no existe en el servidor
 * (se cambió la clave o se borró), se olvida en este dispositivo.
 */
export async function loginWithPasskey() {
  const start = await apiPublicCall("/auth/passkeys/login/options", {
    method: "POST",
    body: JSON.stringify({ credential_ids: rememberedIds() }),
  });
  if (!start?.options) return { error: start?.error || "No se pudo entrar con la huella" };
  const { challenge_id: challengeId, options } = start;
  const publicKey = {
    ...options,
    challenge: toBytes(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((c) => ({ ...c, id: toBytes(c.id) })),
  };
  let credential;
  try {
    credential = await navigator.credentials.get({ publicKey });
  } catch (_error) {
    return { cancelled: true };
  }
  if (!credential) return { cancelled: true };
  const response = credential.response;
  const result = await apiPublicCall("/auth/passkeys/login/verify", {
    method: "POST",
    body: JSON.stringify({
      challenge_id: challengeId,
      credential: {
        id: credential.id,
        rawId: toBase64url(credential.rawId),
        type: credential.type,
        authenticatorAttachment: credential.authenticatorAttachment || undefined,
        clientExtensionResults: credential.getClientExtensionResults?.() || {},
        response: {
          clientDataJSON: toBase64url(response.clientDataJSON),
          authenticatorData: toBase64url(response.authenticatorData),
          signature: toBase64url(response.signature),
          userHandle: response.userHandle ? toBase64url(response.userHandle) : undefined,
        },
      },
    }),
  });
  if (result?.success && result.token) {
    saveIds([credential.id, ...rememberedIds().filter((id) => id !== credential.id)]);
    return { token: result.token };
  }
  if (result?.code === "passkey_unknown") forgetPasskey(credential.id);
  return { error: result?.error || "No se pudo entrar con la huella" };
}
