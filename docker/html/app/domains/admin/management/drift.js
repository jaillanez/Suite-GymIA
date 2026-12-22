import { escapeHtml } from "../../../core/security/html.js";
import { avatar } from "./visual.js";

const BTN_PRIMARY = "padding:8px 14px; background:#1f9d55; border:none; border-radius:10px; color:#fff; cursor:pointer; font-weight:600; font-size:13px; text-decoration:none; display:inline-flex; align-items:center; gap:6px;";
const BTN_SECONDARY = "padding:7px 12px; background:transparent; border:1px solid var(--border); border-radius:10px; color:var(--text); cursor:pointer; font-size:12px;";
const INPUT = "padding:8px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const LEVELS = {
  alta: { label: "Prioridad alta", color: "var(--orange, #e68a00)" },
  media: { label: "Para mirar", color: "var(--teal, #1a5f66)" },
};

function shortDate(iso) {
  if (!iso) return "";
  const date = new Date(iso.length <= 10 ? `${iso}T12:00:00` : iso);
  return date.toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit" });
}

/**
 * «Se están alejando»: alumnas que dejaron de venir, faltaron seguido, vinieron una sola vez o no renovaron.
 * Lo deciden reglas fijas del servidor (drift.py). El estudio les escribe por WhatsApp con un mensaje listo
 * y anota el contacto, así nadie le escribe dos veces y se ve cuántas volvieron.
 * @param {{ apiCall: Function }} deps
 */
export function createDriftHandlers({ apiCall }) {
  let data = null;
  let notice = null;           // {ok, text, undo?: id de alumna}
  const justSaved = new Map(); // id de alumna → id del contacto recién anotado (para «Deshacer»)
  const root = () => document.getElementById("admin-drift");

  async function loadAdminDrift() {
    if (!root()) return;
    if (!data) root().innerHTML = '<div class="loading">Buscando alumnas que se están alejando...</div>';
    const response = await apiCall("/v1/admin/drifting-members");
    if (!response?.items) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudo cargar la lista.")}</p>`;
      data = null;
      return;
    }
    data = response;
    render();
  }

  function card(item) {
    const level = LEVELS[item.level] || LEVELS.media;
    const name = [item.name, item.last_name].filter(Boolean).join(" ");
    const facts = [
      item.last_visit ? `Última clase: ${shortDate(item.last_visit)}` : "",
      item.slot ? `Suele venir: ${item.slot}` : "",
      item.plan ? `Abono: ${item.plan}${item.plan_end_date ? ` (vence ${shortDate(item.plan_end_date)})` : ""}` : "",
      item.branch_name || "",
    ].filter(Boolean);
    const contact = item.last_contact;
    return `
      <li data-member="${item.id}" style="padding:14px; border:1px solid var(--border); border-radius:14px; background:var(--card); display:grid; gap:10px;">
        <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
          ${avatar(name, 40)}
          <div style="flex:1; min-width:140px;">
            <div style="font-weight:700; font-size:15px;">${escapeHtml(name)}</div>
            <div style="font-size:12px; color:var(--text-muted);">${escapeHtml(facts.join(" · "))}</div>
          </div>
          <span style="padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; color:${level.color};
            background:color-mix(in srgb, ${level.color} 14%, transparent);">${level.label}</span>
        </div>
        <ul style="margin:0; padding-left:18px; font-size:13px; line-height:1.5;">
          ${item.reasons.map((r) => `<li>${escapeHtml(r.text)}</li>`).join("")}
        </ul>
        ${contact ? `<p style="margin:0; font-size:12px; color:var(--text-muted);">
          Último contacto: ${escapeHtml(contact.channel_label)} el ${escapeHtml(shortDate(contact.at))}${contact.by ? ` (${escapeHtml(contact.by)})` : ""}${contact.note ? ` — «${escapeHtml(contact.note)}»` : ""}
        </p>` : ""}
        <details ${item.contacted ? "" : "open"}>
          <summary style="cursor:pointer; font-size:12px; color:var(--text-muted);">Mensaje sugerido (podés cambiarlo)</summary>
          <label for="drift-msg-${item.id}" class="sr-only" style="position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0);">Mensaje para ${escapeHtml(name)}</label>
          <textarea id="drift-msg-${item.id}" data-role="message" rows="3" maxlength="600" style="${INPUT} width:100%; margin-top:6px; resize:vertical;">${escapeHtml(item.message)}</textarea>
        </details>
        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
          ${item.whatsapp
            ? `<a data-wa="${item.id}" href="https://wa.me/${encodeURIComponent(item.whatsapp)}" target="_blank" rel="noopener" style="${BTN_PRIMARY}">Escribir por WhatsApp</a>`
            : `<span style="font-size:12px; color:var(--text-muted);">Sin celular cargado: agregalo en su ficha para escribirle.</span>`}
          <button type="button" data-other="${item.id}" aria-expanded="false" style="${BTN_SECONDARY}">La contacté de otra forma</button>
        </div>
        <form data-role="other-form" data-member="${item.id}" style="display:none; gap:8px; flex-wrap:wrap; align-items:center;">
          <label style="font-size:12px;">Cómo
            <select name="channel" style="${INPUT}">
              ${(data.channels || []).filter((c) => c.key !== "whatsapp").map((c) => `<option value="${escapeHtml(c.key)}">${escapeHtml(c.label)}</option>`).join("")}
            </select></label>
          <input name="note" maxlength="300" placeholder="Nota (opcional): ej. vuelve en enero" style="${INPUT} flex:1; min-width:160px;" aria-label="Nota">
          <button type="submit" style="${BTN_SECONDARY}">Anotar</button>
        </form>
      </li>`;
  }

  function render() {
    const pending = data.items.filter((i) => !i.contacted);
    const contacted = data.items.filter((i) => i.contacted);
    const intro = `<p style="margin:0 0 12px; font-size:13px; color:var(--text-muted); line-height:1.5;">
      Alumnas que dejaron de venir, faltaron seguido, vinieron una sola vez o no renovaron el abono.
      Las que tienen una clase reservada no aparecen. Cuando le escribís, queda anotado para que nadie le escriba dos veces.</p>`;
    const back = data.back ? `<p style="margin:0 0 12px; padding:10px 12px; border-radius:12px; font-size:13px;
      background:color-mix(in srgb, var(--success, #16a34a) 12%, transparent);">💚 En los últimos 30 días
      ${data.back === 1 ? "volvió 1 alumna" : `volvieron ${data.back} alumnas`} después de que el estudio le${data.back === 1 ? "" : "s"} escribió.</p>` : "";
    const message = notice ? `<p role="status" style="margin:0 0 12px; font-size:13px; color:${notice.ok ? "var(--success)" : "var(--danger)"};">${escapeHtml(notice.text)}
      ${notice.undo ? ` <button type="button" data-undo="${notice.undo}" style="background:none; border:none; color:var(--teal); cursor:pointer; text-decoration:underline; font-size:13px; padding:0;">Deshacer</button>` : ""}</p>` : "";
    let body;
    if (!data.items.length) {
      body = data.tracking_start
        ? `<p style="padding:18px; text-align:center; border:1px dashed var(--border); border-radius:14px; font-size:14px;">🌿 Nadie se está alejando por ahora. Todas vienen o tienen una clase reservada.</p>`
        : `<p style="padding:18px; text-align:center; border:1px dashed var(--border); border-radius:14px; font-size:14px;">Cuando las alumnas empiecen a reservar con la app, acá vas a ver a las que dejan de venir.</p>`;
    } else {
      body = `
        ${pending.length ? `<ul style="list-style:none; padding:0; margin:0; display:grid; gap:12px;">${pending.map(card).join("")}</ul>`
          : `<p style="font-size:14px;">Ya contactaste a todas. 👏</p>`}
        ${contacted.length ? `<details style="margin-top:16px;">
          <summary style="cursor:pointer; font-weight:600; font-size:14px;">Ya contactadas (${contacted.length})</summary>
          <ul style="list-style:none; padding:0; margin:12px 0 0; display:grid; gap:12px;">${contacted.map(card).join("")}</ul>
        </details>` : ""}`;
    }
    root().innerHTML = intro + back + message + body;
    bind();
  }

  async function record(memberId, channel, note) {
    const response = await apiCall(`/v1/admin/members/${memberId}/followups`, {
      method: "POST",
      body: JSON.stringify({ channel, note }),
    });
    if (!response?.success) {
      notice = { ok: false, text: response?.error || "No se pudo anotar el contacto." };
      render();
      return;
    }
    justSaved.set(memberId, response.id);
    const who = data.items.find((i) => i.id === memberId)?.short_name || "la alumna";
    notice = { ok: true, text: `✓ Anotamos el contacto con ${who} y pasó a «Ya contactadas».`, undo: memberId };
    await loadAdminDrift();
  }

  function bind() {
    const el = root();
    el.querySelectorAll("[data-wa]").forEach((link) => link.addEventListener("click", () => {
      const id = Number(link.dataset.wa);
      const text = el.querySelector(`li[data-member="${id}"] [data-role="message"]`)?.value || "";
      link.href = `https://wa.me/${encodeURIComponent(data.items.find((i) => i.id === id)?.whatsapp || "")}?text=${encodeURIComponent(text)}`;
      // Se abre WhatsApp (pestaña nueva) y acá queda anotado el contacto.
      setTimeout(() => record(id, "whatsapp", ""), 0);
    }));
    el.querySelectorAll("[data-other]").forEach((button) => button.addEventListener("click", () => {
      const form = el.querySelector(`form[data-role="other-form"][data-member="${button.dataset.other}"]`);
      const open = form.style.display === "none";
      form.style.display = open ? "flex" : "none";
      button.setAttribute("aria-expanded", String(open));
      if (open) form.querySelector("select")?.focus();
    }));
    el.querySelectorAll('form[data-role="other-form"]').forEach((form) => form.addEventListener("submit", (event) => {
      event.preventDefault();
      record(Number(form.dataset.member), form.channel.value, form.note.value);
    }));
    el.querySelectorAll("[data-undo]").forEach((button) => button.addEventListener("click", async () => {
      const memberId = Number(button.dataset.undo);
      const followupId = justSaved.get(memberId);
      const response = await apiCall(`/v1/admin/members/${memberId}/followups/${followupId}`, { method: "DELETE" });
      justSaved.delete(memberId);
      notice = response?.success ? null : { ok: false, text: response?.error || "No se pudo deshacer." };
      await loadAdminDrift();
    }));
  }

  return { loadAdminDrift };
}
