import { escapeHtml } from "../../../core/security/html.js";
import { canVoidMovement } from "../../../core/auth/current-user.js";
import { formatIsoDate, formatPrice, newIdempotencyKey } from "./membership-types.js";
import { METHOD_LABELS, methodOptions, showFieldErrors } from "./payment-fields.js";

const INPUT = "padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";
const CARD = "padding:16px; border:1px solid var(--border); border-radius:12px;";
const TD = "padding:8px; font-size:13px; vertical-align:top; border-top:1px solid var(--border);";
const KIND_LABELS = { payment: "Cobro", income: "Ingreso", expense: "Egreso" };
const EXPIRING_DAYS = 3;

function addDays(iso, days) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

function whenText(daysLeft, endIso) {
  if (daysLeft === 0) return "hoy";
  if (daysLeft === 1) return "mañana";
  return `el ${formatIsoDate(endIso).slice(0, 5)}`;
}

/** Mensaje prearmado de WhatsApp para avisar el vencimiento. */
export function expiringMessage(member, gymName) {
  const debt = member.balance > 0 ? ` Tenés un saldo pendiente de ${formatPrice(member.balance)}.` : "";
  const plan = member.plan ? ` ${member.plan}` : "";
  return `¡Hola ${member.name}! Te escribimos de ${gymName}. Tu abono${plan} vence ${whenText(member.days_left, member.plan_end_date)}.${debt} ¿Querés renovarlo? ¡Te esperamos!`;
}

/**
 * Sección "Caja": vencimientos para avisar, movimientos del día, otros ingresos/egresos y cierre.
 * @param {{ apiCall: Function }} deps
 */
export function createCashHandlers({ apiCall }) {
  let day = null;
  let branchId = "";
  let branches = [];
  let cash = null;
  let expiring = null;
  let requestId = 0;

  const root = () => document.getElementById("admin-cash");

  async function loadAdminCash() {
    if (!root()) return;
    root().innerHTML = '<div class="loading">Cargando caja...</div>';
    const [branchesResponse, expiringResponse] = await Promise.all([
      apiCall("/v1/admin/branches"),
      apiCall(`/v1/admin/members/expiring?days=${EXPIRING_DAYS}`),
    ]);
    branches = (branchesResponse?.branches || []).filter((b) => b.is_active !== false);
    if (!branches.some((b) => String(b.id) === branchId)) branchId = "";
    expiring = expiringResponse?.members ? expiringResponse : { members: [], gym_name: "", error: expiringResponse?.error };
    await loadDay();
  }

  async function loadDay(message) {
    const current = ++requestId;
    const params = new URLSearchParams();
    if (day) params.set("date", day);
    if (branchId) params.set("branch_id", branchId);
    const response = await apiCall(`/v1/admin/cash?${params}`);
    if (current !== requestId) return;
    if (!response?.summary) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudo cargar la caja.")}</p>`;
      return;
    }
    cash = response;
    day = response.date;
    // Recepción de una sucursal con cajas separadas ve siempre la de su sucursal.
    if (response.branch_locked) branchId = String(response.branch_id);
    render(message);
  }

  function render(message) {
    root().innerHTML = `
      <div style="display:grid; gap:18px;">
        ${renderExpiring()}
        <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end;">
          <button type="button" data-day="${addDays(day, -1)}" aria-label="Día anterior" style="${BTN_SECONDARY}">◀</button>
          <div>
            <label for="cash-day" style="${LABEL}">Día de caja</label>
            <input id="cash-day" type="date" max="${cash.today}" value="${day}" style="${INPUT}">
          </div>
          ${day < cash.today ? `<button type="button" data-day="${addDays(day, 1)}" aria-label="Día siguiente" style="${BTN_SECONDARY}">▶</button>
            <button type="button" data-day="${cash.today}" style="${BTN_SECONDARY}">Hoy</button>` : ""}
          ${cash.branch_locked ? `
            <div>
              <span style="${LABEL}">Sucursal</span>
              <strong style="font-size:13px;">${escapeHtml(branches.find((b) => String(b.id) === branchId)?.name || "")}</strong>
            </div>` : branches.length ? `
            <div>
              <label for="cash-branch" style="${LABEL}">Sucursal</label>
              <select id="cash-branch" style="${INPUT}">
                <option value="">${cash.cash_per_branch ? "Todas (solo ver)" : "Todas"}</option>
                ${branches.map((b) => `<option value="${b.id}" ${String(b.id) === branchId ? "selected" : ""}>${escapeHtml(b.name)}</option>`).join("")}
              </select>
            </div>` : ""}
        </div>
        <div data-role="message" role="status" aria-live="polite" style="font-size:13px;"></div>
        ${renderTotals()}
        ${renderMovements()}
        ${renderAddForm()}
        ${renderClosure()}
      </div>`;
    bind();
    if (message) showMessage(message.text, message.ok);
  }

  function reminderBadge(reminder) {
    if (!reminder) return "";
    const states = {
      sent: ["Aviso enviado", "var(--success)"],
      failed: ["Aviso falló", "var(--danger)"],
      skipped: ["Aviso no enviado", "var(--orange)"],
      pending: ["Enviando aviso", "var(--text-muted)"],
    };
    const [text, color] = states[reminder.status] || [reminder.status, "var(--text-muted)"];
    const when = reminder.sent_at ? ` ${new Date(reminder.sent_at + "Z").toLocaleDateString("es-AR", { day: "numeric", month: "numeric" })}` : "";
    return `<span title="${escapeHtml(reminder.error || "")}" style="font-size:11px; font-weight:700; color:${color};">${escapeHtml(text + when)}</span>`;
  }

  function renderExpiring() {
    const list = expiring.members.filter((m) => !branchId || !m.branch_id || String(m.branch_id) === branchId);
    const rows = list.map((m) => {
      const name = `${m.name} ${m.last_name || ""}`.trim();
      const link = m.whatsapp
        ? `<a href="https://wa.me/${encodeURIComponent(m.whatsapp)}?text=${encodeURIComponent(expiringMessage(m, expiring.gym_name))}" target="_blank" rel="noopener" style="${BTN_PRIMARY} display:inline-block; text-decoration:none; font-size:12px; background:#1f9d55;">WhatsApp</a>`
        : `<span style="font-size:12px; color:var(--text-muted);">${m.phone ? `Revisar celular: ${escapeHtml(m.phone)}` : "Sin celular cargado"}</span>`;
      return `
        <li style="display:flex; flex-wrap:wrap; gap:8px; justify-content:space-between; align-items:center; padding:8px 0; border-top:1px solid var(--border);">
          <span style="font-size:13px;"><strong>${escapeHtml(name)}</strong> · ${escapeHtml(m.plan || "Abono")} · vence ${escapeHtml(whenText(m.days_left, m.plan_end_date))}
            ${m.balance > 0 ? ` · <strong style="color:var(--danger);">debe ${escapeHtml(formatPrice(m.balance))}</strong>` : ""}</span>
          <span style="display:flex; gap:8px; align-items:center;">${reminderBadge(m.reminder)}${link}</span>
        </li>`;
    }).join("");
    return `
      <section style="${CARD}">
        <h4 style="font-size:14px;">Vencen en los próximos ${EXPIRING_DAYS} días (sin renovar)</h4>
        <p style="font-size:12px; color:var(--text-muted); margin-top:2px;">${expiring.auto_whatsapp
          ? "El aviso automático por WhatsApp está activado: el botón sirve para escribir de nuevo o a mano."
          : "El aviso automático por WhatsApp está apagado (se activa en Config. Gimnasio): usá el botón para avisar a mano."}</p>
        ${expiring.error ? `<p style="color:var(--danger); font-size:13px;">${escapeHtml(expiring.error)}</p>` : ""}
        ${rows ? `<ul style="list-style:none; margin-top:6px;">${rows}</ul>` : '<p style="font-size:13px; color:var(--text-muted); margin-top:6px;">Nadie por vencer.</p>'}
      </section>`;
  }

  function renderTotals() {
    const s = cash.summary;
    const box = (title, value, detail, highlight) => `
      <div style="${CARD} ${highlight ? "border-color:var(--teal);" : ""}">
        <div style="font-size:12px; color:var(--text-muted);">${title}</div>
        <div style="font-size:20px; font-weight:700; margin-top:4px;">${escapeHtml(formatPrice(value))}</div>
        ${detail ? `<div style="font-size:11px; color:var(--text-muted); margin-top:2px;">${detail}</div>` : ""}
      </div>`;
    const byMethod = Object.entries(METHOD_LABELS).map(([key, label]) => {
      const m = s.by_method[key] || { in: 0, out: 0, net: 0 };
      return box(label, m.net, m.out ? `Entró ${escapeHtml(formatPrice(m.in))} · salió ${escapeHtml(formatPrice(m.out))}` : "", false);
    }).join("");
    return `
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:12px;">
        ${box("Efectivo que tiene que haber", s.cash_expected, "Cobros e ingresos menos egresos en efectivo", true)}
        ${byMethod}
        ${box("Total del día", s.total_net, `${escapeHtml(s.count)} movimiento(s)`, false)}
      </div>`;
  }

  function renderMovements() {
    if (!cash.movements.length) return '<p style="font-size:13px; color:var(--text-muted);">No hay movimientos este día.</p>';
    const canVoid = !cash.closure;
    const rows = cash.movements.map((p) => {
      const concept = p.kind === "payment"
        ? `${p.member_name || ""}${p.contract_name ? ` · Abono ${p.contract_name}` : p.description ? ` · ${p.description}` : ""}`
        : p.description;
      const sign = p.kind === "expense" ? "−" : "";
      const style = p.voided ? "opacity:0.55; text-decoration:line-through;" : "";
      return `
        <tr>
          <td style="${TD} ${style} white-space:nowrap;">${escapeHtml((p.recorded_at || "").slice(11, 16))}</td>
          <td style="${TD} ${style}">${escapeHtml(KIND_LABELS[p.kind])}</td>
          <td style="${TD} ${style}">${escapeHtml(concept)}${cash.cash_per_branch && !branchId && p.branch_name ? ` <span style="color:var(--text-muted);">· ${escapeHtml(p.branch_name)}</span>` : ""}</td>
          <td style="${TD} ${style}">${escapeHtml(METHOD_LABELS[p.method] || p.method)}</td>
          <td style="${TD} ${style} text-align:right; white-space:nowrap; ${p.kind === "expense" ? "color:var(--danger);" : ""}">${sign}${escapeHtml(formatPrice(p.amount))}</td>
          <td style="${TD} font-size:12px; color:var(--text-muted);">${escapeHtml(p.created_by_name || "")}</td>
          <td style="${TD} text-align:right;">${p.voided
            ? `<span style="font-size:11px; color:var(--text-muted);">Anulado: ${escapeHtml(p.void_reason)}</span>`
            : canVoid && canVoidMovement(p, cash.today) ? `<button type="button" data-void="${escapeHtml(p.id)}" style="${BTN_SECONDARY}">Anular</button>` : ""}</td>
        </tr>`;
    }).join("");
    return `
      <div style="overflow-x:auto;">
        <table style="width:100%; border-collapse:collapse;">
          <thead><tr>${["Hora", "Tipo", "Concepto", "Medio", "Monto", "Cargó", ""].map((h, i) =>
            `<th style="text-align:${i === 4 ? "right" : "left"}; padding:8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">${h}</th>`).join("")}</tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  function renderAddForm() {
    if (cash.closure) return "";
    const needsBranch = cash.cash_per_branch && !branchId;
    if (needsBranch) return '<p style="font-size:13px; color:var(--text-muted);">Cada sucursal tiene su caja: elegí una para cargar movimientos o cerrarla.</p>';
    return `
      <form data-role="add-form" novalidate style="${CARD}">
        <h4 style="font-size:14px;">Otro ingreso o egreso</h4>
        <p style="font-size:12px; color:var(--text-muted); margin-top:2px;">Los cobros de abonos se cargan desde la ficha del alumno (Clientes).</p>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-top:10px;">
          <div>
            <label for="cash-kind" style="${LABEL}">Tipo</label>
            <select id="cash-kind" name="kind" style="${INPUT} width:100%;"><option value="expense">Egreso (sale plata)</option><option value="income">Ingreso</option></select>
          </div>
          <div style="grid-column:span 2;">
            <label for="cash-description" style="${LABEL}">Descripción</label>
            <input id="cash-description" name="description" maxlength="200" placeholder="Ej.: artículos de limpieza" style="${INPUT} width:100%;">
            <div data-error-for="description" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
          <div>
            <label for="cash-amount" style="${LABEL}">Monto ($)</label>
            <input id="cash-amount" name="amount" inputmode="decimal" style="${INPUT} width:100%;">
            <div data-error-for="amount" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
          <div>
            <label for="cash-method" style="${LABEL}">Medio</label>
            <select id="cash-method" name="method" style="${INPUT} width:100%;">${methodOptions()}</select>
          </div>
        </div>
        <div style="display:flex; justify-content:flex-end; margin-top:12px;"><button type="submit" style="${BTN_PRIMARY}">Agregar</button></div>
      </form>`;
  }

  function renderClosure() {
    const closed = (c) => {
      const diff = c.difference === 0 ? "sin diferencia"
        : c.difference > 0 ? `sobran ${formatPrice(c.difference)}` : `faltan ${formatPrice(-c.difference)}`;
      return `<li style="font-size:13px; padding:4px 0;">${c.branch_name ? `<strong>${escapeHtml(c.branch_name)}</strong>: ` : ""}cerrada por ${escapeHtml(c.closed_by_name || "-")} · esperado ${escapeHtml(formatPrice(c.expected_cash))} · contado ${escapeHtml(formatPrice(c.counted_cash))} ·
        <strong style="color:${c.difference === 0 ? "var(--success)" : "var(--danger)"};">${escapeHtml(diff)}</strong>${c.note ? ` · ${escapeHtml(c.note)}` : ""}</li>`;
    };
    if (cash.closure) {
      return `<section style="${CARD}"><h4 style="font-size:14px;">Caja cerrada</h4><ul style="list-style:none; margin-top:6px;">${closed(cash.closure)}</ul>
        <p style="font-size:12px; color:var(--text-muted); margin-top:6px;">Ya no se pueden cargar ni anular movimientos de este día.</p></section>`;
    }
    if (!cash.closable) {
      return cash.closures.length ? `<section style="${CARD}"><h4 style="font-size:14px;">Cierres del día</h4><ul style="list-style:none; margin-top:6px;">${cash.closures.map(closed).join("")}</ul></section>` : "";
    }
    return `
      <form data-role="close-form" novalidate style="${CARD}">
        <h4 style="font-size:14px;">Cerrar caja${branchId ? ` · ${escapeHtml(branches.find((b) => String(b.id) === branchId)?.name || "")}` : ""}</h4>
        <p style="font-size:12px; color:var(--text-muted); margin-top:2px;">Contá el efectivo y cargalo: queda registrada la diferencia y el día no se puede modificar más.</p>
        <div style="display:flex; flex-wrap:wrap; gap:12px; align-items:flex-end; margin-top:10px;">
          <div>
            <label for="cash-counted" style="${LABEL}">Efectivo contado ($)</label>
            <input id="cash-counted" name="counted_cash" inputmode="decimal" required style="${INPUT}">
          </div>
          <div style="flex:1; min-width:200px;">
            <label for="cash-note" style="${LABEL}">Nota (opcional)</label>
            <input id="cash-note" name="note" maxlength="300" style="${INPUT} width:100%;">
          </div>
          <button type="submit" style="${BTN_PRIMARY}">Cerrar caja</button>
        </div>
      </form>`;
  }

  function showMessage(text, ok) {
    const slot = root().querySelector('[data-role="message"]');
    slot.style.color = ok ? "var(--success)" : "var(--danger)";
    slot.textContent = text;
    slot.scrollIntoView({ block: "nearest" });
  }

  function goTo(nextDay) {
    if (!nextDay || nextDay > cash.today) return;
    day = nextDay;
    loadDay();
  }

  function bind() {
    root().querySelectorAll("[data-day]").forEach((button) => button.addEventListener("click", () => goTo(button.dataset.day)));
    root().querySelector("#cash-day").addEventListener("change", (event) => goTo(event.target.value));
    root().querySelector("#cash-branch")?.addEventListener("change", (event) => {
      branchId = event.target.value;
      loadDay();
    });

    root().querySelectorAll("[data-void]").forEach((button) => button.addEventListener("click", async () => {
      const reason = prompt("¿Por qué se anula este movimiento? (queda registrado)");
      if (reason === null) return;
      if (!reason.trim()) {
        showMessage("Para anular hay que indicar el motivo.", false);
        return;
      }
      button.disabled = true;
      const response = await apiCall(`/v1/admin/payments/${encodeURIComponent(button.dataset.void)}/void`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      await loadDay(response?.success ? { ok: true, text: "Movimiento anulado." } : { ok: false, text: response?.error || "No se pudo anular." });
    }));

    const addForm = root().querySelector('[data-role="add-form"]');
    if (addForm) {
      const key = newIdempotencyKey();
      addForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const submit = addForm.querySelector('button[type="submit"]');
        submit.disabled = true;
        const response = await apiCall("/v1/admin/payments", {
          method: "POST",
          headers: { "Idempotency-Key": key },
          body: JSON.stringify({
            kind: addForm.elements.kind.value,
            description: addForm.elements.description.value,
            amount: addForm.elements.amount.value,
            method: addForm.elements.method.value,
            paid_on: day,
            branch_id: branchId ? Number(branchId) : null,
          }),
        });
        submit.disabled = false;
        if (!response?.payment) {
          showFieldErrors(addForm, response?.fields);
          showMessage(response?.error || "No se pudo agregar el movimiento.", false);
          return;
        }
        await loadDay({ ok: true, text: `${KIND_LABELS[response.payment.kind]} de ${formatPrice(response.payment.amount)} agregado.` });
      });
    }

    const closeForm = root().querySelector('[data-role="close-form"]');
    closeForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const counted = closeForm.elements.counted_cash.value.trim();
      if (!counted) {
        showMessage("Cargá el efectivo contado.", false);
        return;
      }
      if (!confirm(`¿Cerrar la caja del ${formatIsoDate(day)}? Después no se pueden cargar ni anular movimientos de ese día.`)) return;
      const response = await apiCall("/v1/admin/cash/close", {
        method: "POST",
        body: JSON.stringify({ date: day, branch_id: branchId ? Number(branchId) : null, counted_cash: counted, note: closeForm.elements.note.value }),
      });
      if (!response?.success) {
        showMessage(response?.error || "No se pudo cerrar la caja.", false);
        return;
      }
      const diff = response.difference;
      await loadDay({ ok: diff === 0, text: diff === 0 ? "Caja cerrada sin diferencias." : `Caja cerrada: ${diff > 0 ? "sobran" : "faltan"} ${formatPrice(Math.abs(diff))}.` });
    });
  }

  return { loadAdminCash };
}
