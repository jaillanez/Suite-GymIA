const HTML_ESCAPES = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/**
 * Escapa un valor para insertarlo en un template HTML (texto o atributo entre comillas).
 * Usar siempre con datos que vienen del servidor o del usuario antes de asignarlos vía innerHTML.
 * null/undefined se convierten en cadena vacía.
 * @param {unknown} value
 * @returns {string}
 */
export function escapeHtml(value) {
  if (value === null || value === undefined) {
    return "";
  }
  return String(value).replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);
}
