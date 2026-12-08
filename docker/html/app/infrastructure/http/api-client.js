import { clearSession, getToken } from "../../core/auth/session.js";

const DEFAULT_API_BASE = "/api";
const DEFAULT_TIMEOUT_MS = 15000;

function buildTimeoutSignal(timeoutMs) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  return { signal: controller.signal, timeoutId };
}

async function parseSafeJson(response) {
  try {
    return await response.json();
  } catch (_error) {
    return null;
  }
}

function normalizeErrorPayload(payload, fallback) {
  if (payload && typeof payload === "object") {
    return payload;
  }
  return { error: fallback };
}

/**
 * @param {string} endpoint
 * @param {RequestInit} [options]
 */
export async function apiCallRaw(endpoint, options = {}) {
  // Con FormData el navegador arma el Content-Type multipart (con boundary): no hay que fijarlo.
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers = isFormData ? {} : { "Content-Type": "application/json" };
  const token = getToken();
  const timeoutMs = options.timeoutMs || DEFAULT_TIMEOUT_MS;
  const { signal, timeoutId } = buildTimeoutSignal(timeoutMs);

  const requestOptions = { ...options };
  delete requestOptions.timeoutMs;

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  try {
    return await fetch(`${DEFAULT_API_BASE}${endpoint}`, {
      ...requestOptions,
      headers: { ...headers, ...requestOptions.headers },
      signal,
    });
  } finally {
    clearTimeout(timeoutId);
  }
}

export async function apiCall(endpoint, options = {}) {
  let response;

  try {
    response = await apiCallRaw(endpoint, options);
  } catch (error) {
    if (error?.name === "AbortError") {
      return { error: "La solicitud tardó demasiado. Intenta nuevamente." };
    }
    return { error: "No se pudo conectar con el servidor." };
  }

  if (response.status === 401) {
    clearSession();
    window.location.href = "index.html";
    return null;
  }

  const payload = await parseSafeJson(response);

  if (!response.ok) {
    return normalizeErrorPayload(payload, "Error de conexión con el servidor");
  }

  return normalizeErrorPayload(payload, "Respuesta inválida del servidor");
}

export async function apiPublicCall(endpoint, options = {}) {
  let response;

  try {
    response = await apiCallRaw(endpoint, options);
  } catch (error) {
    if (error?.name === "AbortError") {
      return { error: "La solicitud tardó demasiado. Intenta nuevamente." };
    }
    return { error: "No se pudo conectar con el servidor." };
  }

  const payload = await parseSafeJson(response);

  if (!response.ok) {
    return normalizeErrorPayload(payload, "Error de conexión con el servidor");
  }

  return normalizeErrorPayload(payload, "Respuesta inválida del servidor");
}
