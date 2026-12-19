import { escapeHtml } from "../../../core/security/html.js";
import { enablePush, pushEnabled, pushSupport } from "../../../infrastructure/pwa/push-notifications.js";

const TONES = {
  good: "var(--success, #16a34a)",
  warn: "var(--orange, #e68a00)",
  info: "var(--teal, #1a5f66)",
};
const PUSH_DISMISS_KEY = "gymia_morning_push_dismissed";

/**
 * «Buen día»: lo importante de hoy en pocos renglones (clases llenas o flojas, primeras clases, salud, cumpleaños,
 * abonos por vencer, feriados). Lo arman reglas fijas del servidor; cada renglón lleva a la sección que corresponde.
 * @param {HTMLElement|null} container
 * @param {{ apiCall: Function, navigate?: (page: string) => void }} deps
 */
export async function renderMorningSummary(container, { apiCall, navigate }) {
  if (!container) return;
  const data = await apiCall("/v1/admin/morning-summary");
  if (!data?.success) {
    container.innerHTML = "";
    return;
  }
  container.innerHTML = `
    <section aria-label="Resumen de hoy" style="padding:18px 20px; border-radius:16px; margin-bottom:16px;
      background:linear-gradient(135deg, rgba(230,138,0,0.12), rgba(26,95,102,0.10)); border:1px solid var(--border);">
      <h2 style="font-size:20px; margin:0 0 4px;">${escapeHtml(data.title)}</h2>
      <p style="font-size:14px; margin:0 0 ${data.items.length ? "12px" : "0"};">${escapeHtml(data.headline)}</p>
      ${data.items.length ? `<ul style="list-style:none; padding:0; margin:0; display:grid; gap:8px;">${data.items.map((item) => `
        <li style="display:flex; gap:10px; align-items:center; padding:10px 12px; background:var(--card); border-radius:12px;">
          <span aria-hidden="true" style="flex-shrink:0; width:32px; height:32px; border-radius:50%; display:grid; place-items:center;
            font-size:16px; background:color-mix(in srgb, ${TONES[item.tone] || TONES.info} 16%, transparent);">${escapeHtml(item.icon)}</span>
          <span style="flex:1; min-width:0; font-size:13px; line-height:1.45;">${escapeHtml(item.text)}</span>
          ${navigate && item.page ? `<button type="button" data-go="${escapeHtml(item.page)}" style="flex-shrink:0; padding:5px 10px;
            border:1px solid var(--border); border-radius:8px; background:transparent; color:var(--text); cursor:pointer; font-size:12px;">Ver</button>` : ""}
        </li>`).join("")}</ul>` : ""}
      <div data-role="push" style="margin-top:12px;"></div>
    </section>`;
  container.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => navigate(button.dataset.go)));
  await renderPushOffer(container.querySelector('[data-role="push"]'));
}

/** Ofrece recibir el resumen cada mañana en el celular, si este navegador puede y todavía no lo tiene. */
async function renderPushOffer(slot) {
  if (!slot || localStorage.getItem(PUSH_DISMISS_KEY) === "1" || pushSupport() !== "ok") return;
  if (await pushEnabled().catch(() => false)) return;
  slot.innerHTML = `
    <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; font-size:13px;">
      <span style="flex:1 1 220px;">🔔 Recibí este resumen cada mañana a las 7:30 en tu celular.</span>
      <button type="button" data-push="on" style="padding:7px 12px; border:none; border-radius:8px; background:var(--teal); color:#fff; font-weight:600; cursor:pointer;">Activar</button>
      <button type="button" data-push="no" style="padding:7px 8px; border:none; background:none; color:var(--text-muted); cursor:pointer;">Ahora no</button>
    </div>`;
  slot.querySelector('[data-push="no"]').addEventListener("click", () => {
    localStorage.setItem(PUSH_DISMISS_KEY, "1");
    slot.innerHTML = "";
  });
  slot.querySelector('[data-push="on"]').addEventListener("click", async (event) => {
    event.currentTarget.disabled = true;
    const ok = await enablePush().catch(() => false);
    slot.textContent = ok
      ? "✓ Listo: mañana a las 7:30 te llega el resumen."
      : "No se pudo activar. Revisá que el navegador permita notificaciones para esta página.";
  });
}
