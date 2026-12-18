import { escapeHtml } from "../../../core/security/html.js";
import { describeAffected } from "./class-bookings.js";

const INPUT = "padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";

/** «lunes 21/6» desde aaaa-mm-dd, sin corrimiento de zona horaria. */
function dayLabel(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  const weekday = new Date(y, m - 1, d).toLocaleDateString("es-AR", { weekday: "long" });
  return `${weekday} ${d}/${m}${y !== new Date().getFullYear() ? `/${y}` : ""}`;
}

/**
 * «Feriados del estudio» (en Configuración de clases): días sin clases. Al cargar uno se suspenden sus clases,
 * también las que todavía no se generaron; al borrarlo vuelven.
 * @param {HTMLElement} container
 * @param {{ apiCall: Function, branches: Array<{id:number, name:string}>, canEdit: boolean }} deps
 */
export async function mountHolidays(container, { apiCall, branches = [], canEdit = true }) {
  container.innerHTML = '<div class="loading">Cargando feriados...</div>';
  const data = await apiCall("/v1/admin/holidays");
  if (!data?.holidays) {
    container.innerHTML = `<p style="color:var(--danger);">${escapeHtml(data?.error || "No se pudieron cargar los feriados.")}</p>`;
    return;
  }
  const upcoming = data.holidays.filter((h) => h.date >= data.today);
  const missing = data.national_missing.filter((h) => !h.pending);
  const pending = data.national_missing.filter((h) => h.pending);
  const years = [...new Set(missing.map((h) => Number(h.date.slice(0, 4))))];

  container.innerHTML = `
    <p style="font-size:13px; color:var(--text-muted); margin-bottom:12px;">
      Los días cargados acá no tienen clases: se suspenden solas (también las que todavía no aparecen en Turnos)
      y si alguien estaba anotado se le devuelve la clase y se le avisa. Si borrás un feriado, sus clases vuelven.
    </p>
    <div data-role="msg" role="status" aria-live="polite" style="font-size:13px; margin-bottom:10px;"></div>
    ${canEdit && missing.length ? `
      <div style="padding:12px; border-radius:10px; background:var(--bg3); margin-bottom:14px;">
        <div style="font-size:13px; font-weight:700; margin-bottom:6px;">Feriados nacionales que faltan cargar</div>
        <div style="font-size:12px; color:var(--text-muted); margin-bottom:10px;">${missing.map((h) => `${escapeHtml(dayLabel(h.date))} · ${escapeHtml(h.name)}`).join("<br>")}</div>
        ${years.map((y) => `<button type="button" data-national="${y}" style="${BTN_PRIMARY} margin-right:8px;">Cargar feriados nacionales ${y}</button>`).join("")}
      </div>` : ""}
    ${pending.length ? `<p style="font-size:12px; color:var(--orange); margin-bottom:12px;">A confirmar por el Gobierno: ${pending.map((h) => `${escapeHtml(dayLabel(h.date))} · ${escapeHtml(h.name)}`).join("; ")}. Cuando salga la fecha, cargalo a mano.</p>` : ""}
    ${canEdit ? `
      <form data-role="add" style="display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end; margin-bottom:16px;">
        <div><label for="holiday-date" style="${LABEL}">Fecha</label>
          <input id="holiday-date" type="date" min="${data.today}" required style="${INPUT}"></div>
        <div style="flex:1; min-width:160px;"><label for="holiday-name" style="${LABEL}">Motivo</label>
          <input id="holiday-name" type="text" maxlength="60" placeholder="Feriado, vacaciones, cierre..." style="${INPUT} width:100%;"></div>
        ${branches.length > 1 ? `
          <div><label for="holiday-branch" style="${LABEL}">Sucursal</label>
            <select id="holiday-branch" style="${INPUT}">
              <option value="">Todas</option>
              ${branches.map((b) => `<option value="${Number(b.id)}">${escapeHtml(b.name)}</option>`).join("")}
            </select></div>` : ""}
        <button type="submit" style="${BTN_PRIMARY}">Agregar día sin clases</button>
      </form>` : ""}
    <div style="display:grid; gap:8px;">
      ${upcoming.length ? upcoming.map((h) => `
        <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between; padding:10px 12px; border:1px solid var(--border); border-radius:10px;">
          <div style="min-width:0;">
            <strong style="font-size:14px;">${escapeHtml(dayLabel(h.date))}</strong>
            <span style="font-size:13px; margin-left:6px;">${escapeHtml(h.name)}</span>
            <span style="display:block; font-size:12px; color:var(--text-muted);">${escapeHtml(h.branch_name ? `Solo ${h.branch_name}` : "Todas las sucursales")}${h.suspended ? ` · ${h.suspended} ${h.suspended === 1 ? "clase suspendida" : "clases suspendidas"}` : ""}</span>
          </div>
          ${canEdit ? `<button type="button" data-delete="${Number(h.id)}" data-label="${escapeHtml(`${dayLabel(h.date)} · ${h.name}`)}" style="${BTN_SECONDARY}">Borrar</button>` : ""}
        </div>`).join("") : '<p style="font-size:13px; color:var(--text-muted);">No hay feriados cargados.</p>'}
    </div>`;

  const reload = async (text, ok = true) => {
    await mountHolidays(container, { apiCall, branches, canEdit });
    const msg = container.querySelector('[data-role="msg"]');
    msg.style.color = ok ? "var(--success)" : "var(--danger)";
    msg.textContent = text;
  };
  const people = (response) => (response.affected?.length ? ` ${describeAffected(response)}` : " No había alumnos anotados.");

  container.querySelector('[data-role="add"]')?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type="submit"]');
    button.disabled = true;
    const response = await apiCall("/v1/admin/holidays", {
      method: "POST",
      body: JSON.stringify({
        date: container.querySelector("#holiday-date").value,
        name: container.querySelector("#holiday-name").value,
        branch_id: container.querySelector("#holiday-branch")?.value || null,
      }),
    });
    if (!response?.success) {
      button.disabled = false;
      await reload(response?.error || "No se pudo agregar el día.", false);
      return;
    }
    await reload(`Día agregado: ${response.suspended === 1 ? "1 clase suspendida" : `${response.suspended} clases suspendidas`}.${people(response)}`);
  });

  container.querySelectorAll("[data-national]").forEach((button) => button.addEventListener("click", async () => {
    const year = Number(button.dataset.national);
    if (!confirm(`¿Cargar los feriados nacionales ${year} que faltan? Se suspenden las clases de esos días.`)) return;
    button.disabled = true;
    const response = await apiCall("/v1/admin/holidays/national", { method: "POST", body: JSON.stringify({ year }) });
    if (!response?.success) {
      await reload(response?.error || "No se pudieron cargar.", false);
      return;
    }
    await reload(`Se cargaron ${response.added.length} feriados y se suspendieron ${response.suspended} clases.${people(response)}`);
  }));

  container.querySelectorAll("[data-delete]").forEach((button) => button.addEventListener("click", async () => {
    if (!confirm(`¿Borrar «${button.dataset.label}»? Las clases de ese día vuelven a estar disponibles para reservar.`)) return;
    button.disabled = true;
    const response = await apiCall(`/v1/admin/holidays/${encodeURIComponent(button.dataset.delete)}`, { method: "DELETE" });
    await reload(response?.success
      ? `Feriado borrado. ${response.restored === 1 ? "Volvió 1 clase" : `Volvieron ${response.restored} clases`}.`
      : response?.error || "No se pudo borrar.", Boolean(response?.success));
  }));
}
