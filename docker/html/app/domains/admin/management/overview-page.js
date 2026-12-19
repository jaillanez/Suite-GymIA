import { escapeHtml } from "../../../core/security/html.js";
import { expiringMessage } from "./cash.js";
import { formatIsoDate, formatPrice } from "./membership-types.js";
import { CARD, avatar, dayBar, progressBar, seatDots } from "./visual.js";
import { renderMorningSummary } from "./morning-summary.js";

const EXPIRING_DAYS = 7;
const MAX_EXPIRING = 6;

function longDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  const text = new Date(y, m - 1, d).toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long" });
  return text[0].toUpperCase() + text.slice(1);
}

function kpi({ value, label, detail, page }) {
  return `
    <button type="button" data-page="${page}" style="${CARD} text-align:left; cursor:pointer; font:inherit; color:inherit; display:block; width:100%;">
      <div style="font-family:'Barlow Condensed',sans-serif; font-size:30px; font-weight:700; line-height:1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${value}</div>
      <div style="font-size:13px; font-weight:600; margin-top:8px;">${escapeHtml(label)}</div>
      <div style="font-size:12px; color:var(--text-muted); margin-top:2px;">${escapeHtml(detail)}</div>
    </button>`;
}

function wholePesos(value) {
  return new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS", maximumFractionDigits: 0 }).format(Number(value || 0));
}

function whenText(days) {
  if (days === 0) return "vence hoy";
  if (days === 1) return "vence mañana";
  return `vence en ${days} días`;
}

/**
 * «Resumen»: cómo viene la semana (ocupación, clases de hoy, ingresos y abonos por vencer).
 * @param {{ apiCall: Function, navigate?: (page: string) => void }} deps
 */
export function createOverviewHandlers({ apiCall, navigate }) {
  async function loadAdminDashboard() {
    const container = document.getElementById("admin-dashboard");
    if (!container) return;
    const [data, expiring] = await Promise.all([
      apiCall("/v1/admin/overview"),
      apiCall(`/v1/admin/members/expiring?days=${EXPIRING_DAYS}`),
    ]);
    if (!data?.success) {
      container.innerHTML = `<p style="color:var(--danger);">${escapeHtml(data?.error || "No se pudo cargar el resumen.")}</p>`;
      return;
    }
    const { week, members } = data;
    const expiringList = expiring?.members || [];
    const kpis = [
      kpi({ value: week.percent === null ? "—" : `${week.percent}%`, label: "Ocupación 7 días",
            detail: `${week.booked} de ${week.capacity} lugares`, page: "admin-bookings" }),
      kpi({ value: data.bookings_today, label: "Reservas hoy",
            detail: `${data.today_sessions.length} ${data.today_sessions.length === 1 ? "clase" : "clases"}`, page: "admin-bookings" }),
      kpi({ value: data.absences.percent === null ? "—" : `${data.absences.percent}%`, label: "Ausencias",
            detail: data.absences.marked ? `Última semana · ${data.absences.marked} marcadas` : "Marcá quién vino en Turnos", page: "admin-bookings" }),
      data.income_month === null ? "" : kpi({ value: wholePesos(data.income_month), label: "Cobrado este mes",
            detail: "Cobros e ingresos sin anulados", page: "admin-cash" }),
      kpi({ value: members.active, label: "Alumnos con abono",
            detail: `${members.por_renovar} por renovar · ${members.sin_clases} sin clases`, page: "admin-users" }),
    ].join("");

    container.innerHTML = `
      <div data-role="morning"></div>
      <div style="font-size:13px; color:var(--text-muted);">${escapeHtml(longDate(data.today))}</div>
      <h2 style="font-size:24px; margin:2px 0 16px;">Así viene tu semana</h2>
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:10px; margin-bottom:16px;">${kpis}</div>

      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap:16px; align-items:start;">
        <section style="${CARD}">
          <h3 style="font-size:16px; margin-bottom:14px;">Ocupación por día</h3>
          <div style="display:flex; gap:8px; align-items:flex-end;">${week.days.map(dayBar).join("")}</div>
          ${data.by_branch.length ? `
            <div style="margin-top:18px; display:grid; gap:12px;">
              ${data.by_branch.map((row) => `
                <div>
                  <div style="display:flex; justify-content:space-between; font-size:13px; margin-bottom:5px;">
                    <span style="font-weight:600;">${escapeHtml(row.name)}</span>
                    <span style="color:var(--text-muted);">${row.percent ?? 0}% · ${row.booked} de ${row.capacity}</span>
                  </div>
                  ${progressBar(row.booked, row.capacity)}
                </div>`).join("")}
            </div>` : ""}
        </section>

        ${data.by_class_type.length > 1 ? `
        <section style="${CARD}">
          <h3 style="font-size:16px; margin-bottom:12px;">Lo más pedido</h3>
          <div style="display:grid; gap:12px;">
            ${data.by_class_type.map((row) => `
              <div>
                <div style="display:flex; justify-content:space-between; font-size:13px; margin-bottom:5px;">
                  <span style="font-weight:600;">${escapeHtml(row.name)}</span>
                  <span style="color:var(--text-muted);">${row.percent ?? 0}%</span>
                </div>
                ${progressBar(row.booked, row.capacity, "var(--orange)")}
              </div>`).join("")}
          </div>
        </section>` : ""}

        <section style="${CARD}">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <h3 style="font-size:16px;">Clases de hoy</h3>
            <button type="button" data-page="admin-bookings" style="background:none; border:none; color:var(--orange); font:inherit; font-weight:600; cursor:pointer;">Ver turnos</button>
          </div>
          ${data.today_sessions.length ? data.today_sessions.map((s) => `
            <div style="display:grid; grid-template-columns:52px 1fr auto; gap:4px 10px; align-items:center; padding:8px 0; border-top:1px solid var(--border); ${s.started ? "opacity:0.55;" : ""}">
              <span style="font-weight:700;">${escapeHtml(s.time)}</span>
              <span style="font-size:13px; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml([s.class_type, s.branch_name].filter(Boolean).join(" · "))}</span>
              <span style="font-size:12px; color:var(--text-muted);">${s.booked}/${s.capacity}</span>
              <span></span>
              <div style="grid-column:2 / 4;">${seatDots(s.booked, s.capacity)}</div>
            </div>`).join("") : '<p style="font-size:13px; color:var(--text-muted);">Hoy no hay clases.</p>'}
        </section>

        <section style="${CARD}">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <h3 style="font-size:16px;">Abonos por vencer</h3>
            <span style="font-size:12px; font-weight:700; color:var(--orange); background:rgba(230,138,0,0.12); padding:3px 9px; border-radius:20px;">${expiringList.length}</span>
          </div>
          ${expiringList.length ? expiringList.slice(0, MAX_EXPIRING).map((m) => {
            const name = `${m.name} ${m.last_name || ""}`.trim();
            const link = m.whatsapp
              ? `<a href="https://wa.me/${encodeURIComponent(m.whatsapp)}?text=${encodeURIComponent(expiringMessage(m, expiring.gym_name))}" target="_blank" rel="noopener" style="padding:7px 12px; border:1px solid #1f9d55; color:#1f9d55; border-radius:10px; text-decoration:none; font-size:12px; font-weight:600;">Avisar</a>`
              : '<span style="font-size:11px; color:var(--text-muted);">Sin celular</span>';
            return `
              <div style="display:flex; gap:10px; align-items:center; padding:8px 0; border-top:1px solid var(--border);">
                ${avatar(name, 34)}
                <div style="flex:1; min-width:0;">
                  <div style="font-size:14px; font-weight:600;">${escapeHtml(name)}</div>
                  <div style="font-size:12px; color:var(--text-muted);">${escapeHtml([m.plan, `${whenText(m.days_left)} (${formatIsoDate(m.plan_end_date).slice(0, 5)})`, m.balance > 0 ? `debe ${formatPrice(m.balance)}` : null].filter(Boolean).join(" · "))}</div>
                </div>
                ${link}
              </div>`;
          }).join("") : `<p style="font-size:13px; color:var(--text-muted);">Nadie vence en los próximos ${EXPIRING_DAYS} días sin haber renovado.</p>`}
          ${expiringList.length > MAX_EXPIRING ? `<button type="button" data-page="admin-cash" style="margin-top:8px; background:none; border:none; color:var(--orange); font:inherit; font-weight:600; cursor:pointer;">Ver los ${expiringList.length} en Caja</button>` : ""}
        </section>
      </div>`;
    renderMorningSummary(container.querySelector('[data-role="morning"]'), { apiCall, navigate });

    if (navigate) {
      container.querySelectorAll("[data-page]").forEach((element) => {
        element.addEventListener("click", () => navigate(element.dataset.page));
      });
    }
  }

  return { loadAdminDashboard };
}
