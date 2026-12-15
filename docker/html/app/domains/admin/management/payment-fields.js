import { escapeHtml } from "../../../core/security/html.js";

export const METHOD_LABELS = { efectivo: "Efectivo", billetera: "Billetera virtual", banco: "Banco / transferencia" };

export function methodOptions(selected = "efectivo") {
  return Object.entries(METHOD_LABELS)
    .map(([value, label]) => `<option value="${value}" ${value === selected ? "selected" : ""}>${escapeHtml(label)}</option>`)
    .join("");
}

/** Fecha local de hoy (aaaa-mm-dd), sin pasar por UTC. */
export function todayIso() {
  const now = new Date();
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
}

/** Monto para precargar un campo: "15000" o "15000,50" (el servidor acepta el formato argentino). */
export function amountInputValue(amount) {
  const value = Number(amount || 0);
  return Number.isInteger(value) ? String(value) : value.toFixed(2).replace(".", ",");
}

/** Muestra los errores por campo que devuelve el servidor ({fields: {amount: "..."}}). */
export function showFieldErrors(form, fields = {}) {
  form.querySelectorAll("[data-error-for]").forEach((slot) => (slot.textContent = fields[slot.dataset.errorFor] || ""));
}
