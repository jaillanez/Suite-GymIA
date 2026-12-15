import { getToken, setToken } from "../../core/auth/session.js";
import { apiCallRaw } from "./api-client.js";

const MIN_AGE_SECONDS = 60 * 60;

function tokenIssuedAt(token) {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return Number(payload.iat) || 0;
  } catch (_error) {
    return 0;
  }
}

/**
 * Renueva la sesión al abrir la app: mientras el alumno la use, no vuelve a pedirle la clave.
 * El servidor decide si hace falta un token nuevo; acá solo se evita preguntar con un token recién emitido.
 */
export async function renewSessionIfNeeded() {
  const token = getToken();
  if (!token || Date.now() / 1000 - tokenIssuedAt(token) < MIN_AGE_SECONDS) {
    return;
  }
  try {
    const response = await apiCallRaw("/auth/refresh", { method: "POST" });
    if (!response.ok) return; // Sesión vencida o revocada: la próxima llamada lleva al ingreso.
    const payload = await response.json();
    if (payload?.renewed && payload.token && getToken() === token) {
      setToken(payload.token);
    }
  } catch (_error) {
    // Sin conexión: se reintenta la próxima vez que se abra la app.
  }
}
