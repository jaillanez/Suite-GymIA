import { escapeHtml } from "../../../core/security/html.js";
import { avatar } from "./visual.js";

const BTN_PRIMARY = "padding:7px 12px; background:#1f9d55; border:none; border-radius:10px; color:#fff; cursor:pointer; font-weight:600; font-size:12px; text-decoration:none;";
const BTN_SECONDARY = "padding:6px 10px; background:transparent; border:1px solid var(--border); border-radius:10px; color:var(--text); cursor:pointer; font-size:12px;";
const GROUPS = [
  { key: "hoy", title: "🎉 Hoy" },
  { key: "semana", title: "Esta semana" },
  { key: "proximas", title: "Próximas semanas" },
];

function shortDate(iso) {
  return new Date(iso).toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit" });
}

/**
 * «Cumpleaños»: quién cumple hoy, esta semana y en el próximo mes, con un saludo listo para WhatsApp.
 * El saludo queda anotado (así nadie saluda dos veces) y el lunes «Buen día» recuerda los de la semana.
 * @param {{ apiCall: Function }} deps
 */
export function createBirthdaysHandlers({ apiCall }) {
  let data = null;
  let notice = null; // {ok, text, undo?: {member, id}}
  const root = () => document.getElementById("admin-birthdays");

  async function loadAdminBirthdays() {
    if (!root()) return;
    if (!data) root().innerHTML = '<div class="loading">Buscando cumpleaños...</div>';
    const response = await apiCall("/v1/admin/birthdays");
    if (!response?.items) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudieron cargar los cumpleaños.")}</p>`;
      data = null;
      return;
    }
    data = response;
    render();
  }

  function row(item) {
    const name = [item.name, item.last_name].filter(Boolean).join(" ");
    const today = item.group === "hoy";
    const when = today ? "Hoy" : item.label.charAt(0).toUpperCase() + item.label.slice(1);
    const details = [
      item.turning ? `${when} cumple ${item.turning}` : (today ? "Cumple hoy" : when),
      item.branch_name || "",
    ].filter(Boolean).join(" · ");
    const greeted = item.greeted
      ? `<span style="font-size:12px; color:var(--success, #16a34a); font-weight:600;">✓ Saludada${item.greeted.by ? ` por ${escapeHtml(item.greeted.by)}` : ""} (${escapeHtml(item.greeted.channel_label)}, ${escapeHtml(shortDate(item.greeted.at))})</span>`
      : `${item.whatsapp
          ? `<a data-wa="${item.id}" href="https://wa.me/${encodeURIComponent(item.whatsapp)}?text=${encodeURIComponent(item.greeting)}" target="_blank" rel="noopener" style="${BTN_PRIMARY}">Saludar por WhatsApp</a>`
          : `<span style="font-size:12px; color:var(--text-muted);">Sin celular cargado</span>`}
         <button type="button" data-person="${item.id}" style="${BTN_SECONDARY}">La saludé en persona</button>`;
    return `
      <li style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; padding:12px; border:1px solid ${today ? "var(--orange, #e68a00)" : "var(--border)"};
        border-radius:14px; background:${today ? "color-mix(in srgb, var(--orange, #e68a00) 8%, var(--card))" : "var(--card)"};">
        ${avatar(name, 38)}
        <div style="flex:1; min-width:150px;">
          <div style="font-weight:700; font-size:14px;">${escapeHtml(name)}</div>
          <div style="font-size:12px; color:var(--text-muted);">${escapeHtml(details)}</div>
        </div>
        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">${greeted}</div>
      </li>`;
  }

  function render() {
    const message = notice ? `<p role="status" style="margin:0 0 12px; font-size:13px; color:${notice.ok ? "var(--success)" : "var(--danger)"};">${escapeHtml(notice.text)}
      ${notice.undo ? ` <button type="button" data-undo style="background:none; border:none; color:var(--teal); cursor:pointer; text-decoration:underline; font-size:13px; padding:0;">Deshacer</button>` : ""}</p>` : "";
    const intro = `<p style="margin:0 0 12px; font-size:13px; color:var(--text-muted); line-height:1.5;">
      Saludar a cada alumna en su día es parte de una buena atención: la hace sentir parte del estudio.
      Los lunes, «Buen día» te recuerda los cumpleaños de la semana.</p>`;
    const sections = GROUPS.map((group) => {
      const items = data.items.filter((i) => i.group === group.key);
      if (!items.length) return "";
      return `<h3 style="font-size:14px; margin:16px 0 8px;">${group.title} <span style="color:var(--text-muted); font-weight:400;">(${items.length})</span></h3>
        <ul style="list-style:none; padding:0; margin:0; display:grid; gap:8px;">${items.map(row).join("")}</ul>`;
    }).join("");
    const empty = data.items.length ? "" : `<p style="padding:18px; text-align:center; border:1px dashed var(--border); border-radius:14px; font-size:14px;">
      No hay cumpleaños en el próximo mes${data.total ? "" : " (todavía no hay alumnas cargadas)"}.</p>`;
    const missing = data.missing ? `<p style="margin:16px 0 0; font-size:12px; color:var(--text-muted);">
      ${data.missing === 1 ? "1 alumna no tiene" : `${data.missing} alumnas no tienen`} la fecha de nacimiento cargada: podés agregarla en su ficha, en «Alumnos».</p>` : "";
    root().innerHTML = intro + message + empty + sections + missing;
    bind();
  }

  async function record(memberId, channel) {
    const response = await apiCall(`/v1/admin/members/${memberId}/followups`, {
      method: "POST",
      body: JSON.stringify({ kind: "birthday", channel }),
    });
    const who = data.items.find((i) => i.id === memberId)?.short_name || "la alumna";
    notice = response?.success
      ? { ok: true, text: `✓ Anotamos el saludo a ${who} 🎂`, undo: { member: memberId, id: response.id } }
      : { ok: false, text: response?.error || "No se pudo anotar el saludo." };
    await loadAdminBirthdays();
  }

  function bind() {
    const el = root();
    // El enlace abre WhatsApp en otra pestaña y acá queda anotado el saludo.
    el.querySelectorAll("[data-wa]").forEach((link) => link.addEventListener("click", () => {
      setTimeout(() => record(Number(link.dataset.wa), "whatsapp"), 0);
    }));
    el.querySelectorAll("[data-person]").forEach((button) => button.addEventListener("click", () => {
      button.disabled = true;
      record(Number(button.dataset.person), "en_persona");
    }));
    el.querySelector("[data-undo]")?.addEventListener("click", async () => {
      const { member, id } = notice.undo;
      const response = await apiCall(`/v1/admin/members/${member}/followups/${id}`, { method: "DELETE" });
      notice = response?.success ? null : { ok: false, text: response?.error || "No se pudo deshacer." };
      await loadAdminBirthdays();
    });
  }

  return { loadAdminBirthdays };
}
