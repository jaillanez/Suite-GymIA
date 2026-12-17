import { escapeHtml } from "../../../core/security/html.js";

const MAX_DOTS = 20;
const AVATAR_COLORS = [
  ["#e3f0ef", "#1a5f66"], ["#fcefdc", "#a35f00"], ["#f3e6ee", "#8a3d68"],
  ["#e7eee4", "#4f6b45"], ["#fde8e4", "#b04a3a"], ["#e6ebf5", "#3c5a8c"],
];

/** Color según qué tan llena está una clase: verde con lugar, naranja casi llena, oscuro completa. */
export function fillColor(booked, capacity) {
  if (capacity > 0 && booked >= capacity) return "#2f3b3c";
  if (capacity > 0 && booked / capacity >= 0.75) return "var(--orange)";
  return "var(--teal)";
}

/** Lugares de una clase como puntitos (o una barra si el cupo es grande). */
export function seatDots(booked, capacity) {
  const color = fillColor(booked, capacity);
  const label = `${booked} de ${capacity} lugares ocupados`;
  if (capacity <= 0) return "";
  if (capacity > MAX_DOTS) return progressBar(booked, capacity, color, label);
  const dots = Array.from({ length: capacity }, (_, i) =>
    `<span style="flex:1; height:6px; border-radius:3px; background:${i < booked ? color : "rgba(0,0,0,0.09)"};"></span>`).join("");
  return `<div role="img" aria-label="${label}" style="display:flex; gap:3px; max-width:${capacity * 22}px;">${dots}</div>`;
}

export function progressBar(value, max, color = "var(--teal)", label = "") {
  const pct = max > 0 ? Math.min(Math.round((value * 100) / max), 100) : 0;
  return `<div ${label ? `role="img" aria-label="${escapeHtml(label)}"` : 'aria-hidden="true"'} style="height:6px; border-radius:3px; background:rgba(0,0,0,0.09); overflow:hidden;"><div style="width:${pct}%; height:100%; border-radius:3px; background:${color};"></div></div>`;
}

/** Círculo con las iniciales, con un color fijo por persona. */
export function avatar(name, size = 38) {
  const text = String(name || "?").trim();
  const initials = text.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase() || "?";
  let hash = 0;
  for (const char of text) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  const [bg, fg] = AVATAR_COLORS[hash % AVATAR_COLORS.length];
  return `<span aria-hidden="true" style="flex:none; width:${size}px; height:${size}px; border-radius:50%; background:${bg}; color:${fg}; display:inline-flex; align-items:center; justify-content:center; font-weight:700; font-size:${Math.round(size * 0.34)}px;">${escapeHtml(initials)}</span>`;
}

/** Barra vertical de ocupación de un día (para el gráfico de la semana). */
export function dayBar(day) {
  const pct = day.percent;
  const color = pct === null ? "transparent" : pct >= 100 ? "#2f3b3c" : pct >= 75 ? "var(--orange)" : "var(--teal)";
  const title = pct === null ? `${day.label}: sin clases` : `${day.label}: ${pct}% (${day.booked} de ${day.capacity} lugares)`;
  return `
    <div title="${escapeHtml(title)}" style="flex:1; min-width:0; display:flex; flex-direction:column; align-items:center; gap:6px;">
      <span style="font-size:11px; color:var(--text-muted);">${pct === null ? "—" : `${pct}%`}</span>
      <div style="width:100%; max-width:44px; height:110px; border-radius:10px; background:rgba(0,0,0,0.06); display:flex; align-items:flex-end; overflow:hidden;">
        <div style="width:100%; height:${pct || 0}%; background:${color}; border-radius:10px;"></div>
      </div>
      <span style="font-size:12px; font-weight:${day.label === "Hoy" ? 700 : 500};">${escapeHtml(day.label)}</span>
    </div>`;
}

export const CARD = "background:var(--card); border:1px solid var(--border); border-radius:14px; padding:16px;";
