import { escapeHtml } from "../../../core/security/html.js";
import { apiCallRaw } from "../../../infrastructure/http/api-client.js";
import { canVoidMovement } from "../../../core/auth/current-user.js";
import { amountInputValue, METHOD_LABELS, methodOptions, showFieldErrors, todayIso } from "./payment-fields.js";
import { describeClasses, describeDuration, formatIsoDate, formatPrice, newIdempotencyKey, periodEnd } from "./membership-types.js";

const INPUT = "width:100%; padding:9px 10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:9px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;";
const SECTION = "padding:14px; background:var(--bg3); border:1px solid var(--border); border-radius:12px;";

const CERTIFICATE_BADGES = {
  missing: { text: "Sin certificado", color: "var(--text-muted)", bg: "var(--bg3)" },
  expired: { text: "Certificado vencido", color: "var(--danger)", bg: "rgba(255,107,107,0.15)" },
  expiring: { text: "Certificado por vencer", color: "var(--orange)", bg: "rgba(230,138,0,0.15)" },
  valid: { text: "Certificado vigente", color: "var(--success)", bg: "rgba(78,205,196,0.15)" },
};
const PLAN_BADGES = {
  active: { text: "Abono activo", color: "var(--success)", bg: "rgba(78,205,196,0.15)" },
  inactive: { text: "Abono vencido", color: "var(--danger)", bg: "rgba(255,107,107,0.15)" },
  frozen: { text: "Abono congelado", color: "var(--teal)", bg: "rgba(26,95,102,0.12)" },
};

/** Campos editables de la ficha, en el orden del formulario. */
const FIELDS = [
  { key: "name", label: "Nombre", type: "text", required: true },
  { key: "last_name", label: "Apellido", type: "text" },
  { key: "dni", label: "DNI", type: "text", inputmode: "numeric" },
  { key: "email", label: "Email", type: "email" },
  { key: "phone", label: "Teléfono", type: "tel" },
  { key: "birth_date", label: "Fecha de nacimiento", type: "date" },
  { key: "medical_certificate_until", label: "Vencimiento certificado médico", type: "date" },
  { key: "membership_start", label: "Fecha de alta", type: "date" },
  { key: "plan_end_date", label: "Vencimiento del abono", type: "date" },
  { key: "notes", label: "Notas", type: "textarea", full: true },
];

function badge({ text, color, bg }) {
  return `<span style="padding:4px 10px; border-radius:999px; background:${bg}; color:${color}; font-size:11px; font-weight:700; white-space:nowrap;">${text}</span>`;
}

/**
 * Ficha del socio para el admin: ver/editar datos y habilitar acceso a la app.
 * @param {{ apiCall: Function, onSaved?: () => void }} deps
 * @returns {{ openMemberProfile: (memberId: number) => Promise<void> }}
 */
export function createMemberProfileHandlers({ apiCall, onSaved }) {
  let dialog = null;
  let membershipTypes = [];
  let branches = [];

  function ensureDialog() {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.setAttribute("aria-labelledby", "member-profile-title");
    dialog.className = "member-profile-dialog";
    // margin:auto explícito: el reset global de Menu.html (margin:0) anula el centrado nativo del <dialog>.
    dialog.style.cssText =
      "margin:auto; width:min(760px, 94vw); max-height:90vh; padding:0; border:1px solid var(--border); border-radius:16px; background:var(--card); color:var(--text);";
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close(); // clic en el fondo
    });
    document.body.appendChild(dialog);
    return dialog;
  }

  async function openMemberProfile(memberId) {
    const box = ensureDialog();
    box.innerHTML = `<div style="padding:24px;">Cargando ficha...</div>`;
    if (!box.open) box.showModal();

    const [response, typesResponse, branchesResponse] = await Promise.all([
      apiCall(`/v1/admin/members/${encodeURIComponent(memberId)}`),
      apiCall("/v1/admin/membership-types"),
      apiCall("/v1/admin/branches"),
    ]);
    membershipTypes = (typesResponse?.membership_types || []).filter((t) => t.is_active);
    branches = branchesResponse?.branches || [];
    if (!response?.member) {
      box.innerHTML = `
        <div style="padding:24px;">
          <p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudo cargar la ficha.")}</p>
          <button type="button" data-action="close" style="${BTN_SECONDARY} margin-top:12px;">Cerrar</button>
        </div>`;
      box.querySelector('[data-action="close"]').addEventListener("click", () => box.close());
      return;
    }
    render(response.member);
  }

  function render(member) {
    const box = ensureDialog();
    const fullName = [member.name, member.last_name].filter(Boolean).join(" ");
    const certificate = CERTIFICATE_BADGES[member.medical_certificate_status] || CERTIFICATE_BADGES.missing;
    const plan = PLAN_BADGES[member.plan_status] || PLAN_BADGES.active;

    const branchInput = branches.length
      ? `<div>
          <label for="member-field-branch_id" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Sucursal</label>
          <select id="member-field-branch_id" name="branch_id" style="${INPUT}">
            ${member.branch_id ? "" : '<option value="">Sin sucursal</option>'}
            ${branches.map((b) => `<option value="${escapeHtml(b.id)}" ${b.id === member.branch_id ? "selected" : ""}>${escapeHtml(b.name)}</option>`).join("")}
          </select>
          <div data-error-for="branch_id" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
        </div>`
      : "";

    const fieldInputs = branchInput + FIELDS.map((field) => {
      const id = `member-field-${field.key}`;
      const value = member[field.key] ?? "";
      const control =
        field.type === "textarea"
          ? `<textarea id="${id}" name="${field.key}" rows="3" maxlength="2000" style="${INPUT} resize:vertical;">${escapeHtml(value)}</textarea>`
          : `<input id="${id}" name="${field.key}" type="${field.type}" value="${escapeHtml(value)}" ${field.required ? "required" : ""} ${
              field.inputmode ? `inputmode="${field.inputmode}"` : ""
            } style="${INPUT}">`;
      return `
        <div style="${field.full ? "grid-column:1 / -1;" : ""}">
          <label for="${id}" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">${field.label}${
            field.required ? ' <span style="color:var(--danger);">*</span>' : ""
          }</label>
          ${control}
          <div data-error-for="${field.key}" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
        </div>`;
    }).join("");

    const loginUser = [member.dni && `su DNI (${member.dni})`, member.email && "su email"].filter(Boolean).join(" o ");
    const canHaveAccess = Boolean(member.dni || member.email);
    const accessText = !canHaveAccess
      ? "Sin acceso a la app: cargá el DNI (o el email) y asignale una contraseña."
      : member.app_access_enabled
        ? `Entra a la app con ${loginUser} y su contraseña.`
        : `Todavía no puede entrar a la app: asignale una contraseña. Va a entrar con ${loginUser}.`;

    box.innerHTML = `
      <div style="padding:20px 22px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; gap:12px; align-items:flex-start;">
        <div>
          <h3 id="member-profile-title" style="font-size:18px;">${escapeHtml(fullName)}</h3>
          <div style="margin-top:8px; display:flex; gap:6px; flex-wrap:wrap;">
            ${badge(plan)} ${badge(certificate)}
            ${member.age !== null && member.age !== undefined ? `<span style="font-size:12px; color:var(--text-muted); align-self:center;">${escapeHtml(member.age)} años</span>` : ""}
          </div>
        </div>
        <button type="button" data-action="close" aria-label="Cerrar ficha" style="${BTN_SECONDARY} padding:6px 10px;">×</button>
      </div>
      <div style="padding:18px 22px; overflow-y:auto; max-height:calc(90vh - 90px); display:grid; gap:16px;">
        <form data-role="profile-form" novalidate style="${SECTION}">
          <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px;">${fieldInputs}</div>
          <div data-role="profile-message" role="status" aria-live="polite" style="font-size:13px; margin-top:10px;"></div>
          <div style="margin-top:12px; display:flex; gap:10px; justify-content:flex-end;">
            <button type="button" data-action="close" style="${BTN_SECONDARY}">Cancelar</button>
            <button type="submit" style="${BTN_PRIMARY}">Guardar cambios</button>
          </div>
        </form>

        <div data-role="intake"></div>
        <div data-role="progress"></div>

        ${renderMembership(member)}

        ${renderPayments(member)}

        <form data-role="password-form" style="${SECTION}">
          <h4 style="font-size:14px;">Acceso a la app</h4>
          <p style="font-size:12px; color:var(--text-muted); margin-top:4px;">${escapeHtml(accessText)}</p>
          <div style="display:flex; gap:10px; margin-top:10px; flex-wrap:wrap;">
            <label for="member-new-password" style="position:absolute; left:-9999px;">Nueva contraseña</label>
            <input id="member-new-password" type="password" autocomplete="new-password" minlength="8" placeholder="Nueva contraseña (mín. 8 caracteres)" ${
              canHaveAccess ? "" : "disabled"
            } style="${INPUT} flex:1; min-width:220px;">
            <button type="submit" ${canHaveAccess ? "" : "disabled"} style="${BTN_PRIMARY}${canHaveAccess ? "" : " opacity:0.5; cursor:not-allowed;"}">
              ${member.app_access_enabled ? "Cambiar contraseña" : "Habilitar acceso"}
            </button>
          </div>
          <div data-role="password-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>
        </form>
      </div>
    `;

    box.querySelectorAll('[data-action="close"]').forEach((button) => button.addEventListener("click", () => box.close()));
    bindProfileForm(member);
    bindPasswordForm(member);
    bindMembershipForm(member);
    bindPlanActions(member);
    bindPayments(member);
    loadIntake(member);
    loadProgress(member);
    box.querySelector("#member-field-name")?.focus();
  }

  /** Lo que contestó en «Primera visita»: objetivo, molestias, experiencia, edad y horario. */
  async function loadIntake(member) {
    const response = await apiCall(`/v1/admin/members/${encodeURIComponent(member.id)}/intake`);
    const slot = ensureDialog().querySelector('[data-role="intake"]');
    const intake = response?.intake;
    if (!slot || !intake) return;
    const row = (label, value) => value ? `<div><span style="color:var(--text-muted);">${label}:</span> ${escapeHtml(value)}</div>` : "";
    const conditions = intake.conditions.length ? intake.conditions.join(", ") : "";
    slot.innerHTML = `
      <div style="${SECTION}${intake.careful ? " border-color:var(--orange, #e68a00);" : ""}">
        <h4 style="font-size:14px;">🩺 Primera visita ${intake.careful ? '<span style="font-size:11px; color:var(--orange, #e68a00); font-weight:700;">· consultar con el médico</span>' : ""}</h4>
        <div style="display:grid; gap:4px; font-size:13px; margin-top:8px;">
          ${row("Objetivo", intake.goal)}
          ${row("A tener en cuenta", conditions)}
          ${row("Experiencia", intake.experience)}
          ${row("Edad", intake.age_range)}
          ${row("Horario", intake.preferred_times.join(", "))}
          ${row("Comentario", intake.notes)}
        </div>
      </div>`;
  }

  async function loadProgress(member) {
    const response = await apiCall(`/v1/admin/members/${encodeURIComponent(member.id)}/progress`);
    const slot = ensureDialog().querySelector('[data-role="progress"]');
    if (!slot || !response || response.error) return;
    const next = response.next_milestone ? ` · próximo festejo a las ${Number(response.next_milestone)}` : "";
    const classes = `<p style="font-size:13px; margin-top:6px;">💪 <strong>${Number(response.attended)}</strong> ${response.attended === 1 ? "clase cumplida" : "clases cumplidas"}${next}.</p>`;
    if (!response.shared) {
      slot.innerHTML = `<div style="${SECTION}"><h4 style="font-size:14px;">📸 Avances</h4>${classes}
        <p style="font-size:12px; color:var(--text-muted); margin-top:4px;">Sus fotos y respuestas son privadas. Las vas a ver acá si ella elige compartirlas desde «Mis avances».</p></div>`;
      return;
    }
    const checks = response.checks || [];
    const first = checks.find((c) => c.has_photo);
    const last = [...checks].reverse().find((c) => c.has_photo && c !== first);
    const photo = (check, label) => check
      ? `<figure style="margin:0;"><div data-photo="${Number(check.id)}" data-alt="${escapeHtml(label)}" style="aspect-ratio:3/4; border-radius:10px; background:var(--bg3); display:grid; place-items:center; font-size:12px; color:var(--text-muted); overflow:hidden;">Cargando...</div>
         <figcaption style="font-size:12px; margin-top:4px;"><strong>${escapeHtml(label)}</strong> · ${escapeHtml(formatIsoDate(check.taken_on))}</figcaption></figure>`
      : "";
    const changes = (response.comparison || []).map((r) => `<li>${escapeHtml(r.short)}: <strong>${Number(r.before)} → ${Number(r.after)}</strong> ${r.change === "mejor" ? "⬆️" : r.change === "igual" ? "＝" : "⬇️"}</li>`).join("");
    slot.innerHTML = `
      <div style="${SECTION}">
        <h4 style="font-size:14px;">📸 Avances <span style="font-size:11px; color:var(--text-muted); font-weight:400;">· compartidos por ella</span></h4>
        ${classes}
        ${first ? `<div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:8px; max-width:360px;">${photo(first, "Antes")}${photo(last, "Ahora")}</div>` : ""}
        ${changes ? `<ul style="margin:8px 0 0; padding-left:18px; font-size:13px;">${changes}</ul>` : ""}
        <p style="font-size:12px; color:var(--text-muted); margin-top:6px;">${checks.length ? `${checks.length} ${checks.length === 1 ? "control" : "controles"}` : "Todavía no cargó controles"}${response.next_due ? ` · próximo: ${escapeHtml(formatIsoDate(response.next_due))}` : ""}.</p>
      </div>`;
    slot.querySelectorAll("[data-photo]").forEach(async (box) => {
      try {
        const res = await apiCallRaw(`/v1/admin/members/${encodeURIComponent(member.id)}/progress/${box.dataset.photo}/photo`);
        if (!res.ok) throw new Error("sin foto");
        const url = URL.createObjectURL(await res.blob());
        const img = document.createElement("img");
        img.alt = box.dataset.alt;
        img.style.cssText = "width:100%; height:100%; object-fit:cover;";
        img.addEventListener("load", () => URL.revokeObjectURL(url), { once: true });
        img.src = url;
        box.replaceChildren(img);
      } catch (_error) {
        box.textContent = "No se pudo cargar la foto";
      }
    });
  }

  function renderMembership(member) {
    const current = member.membership_type;
    const classes = member.classes_unlimited
      ? "Clases libres"
      : member.class_credits_total
        ? `${escapeHtml(member.class_credits)} de ${escapeHtml(member.class_credits_total)} clases disponibles`
        : "";
    const summary = current
      ? `<strong>${escapeHtml(current.name)}</strong> · vence ${escapeHtml(formatIsoDate(member.plan_end_date))}${classes ? ` · ${classes}` : ""}`
      : member.plan
        ? `<strong>${escapeHtml(member.plan)}</strong> (cargado como texto, sin tipo de abono) · vence ${escapeHtml(formatIsoDate(member.plan_end_date))}`
        : "Sin abono asignado.";

    const extras = `${renderUpcoming(member)}${renderFreeze(member)}`;

    if (!membershipTypes.length) {
      return `
        <section style="${SECTION}">
          <h4 style="font-size:14px;">Abono</h4>
          <p style="font-size:13px; margin-top:6px;">${summary}</p>
          <p style="font-size:12px; color:var(--text-muted); margin-top:6px;">Para asignar abonos, primero creá los tipos de abono en la sección «Abonos».</p>
          ${extras}
          <div data-role="membership-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>
        </section>`;
    }

    const selectedId = current && membershipTypes.some((t) => t.id === current.id) ? current.id : membershipTypes[0].id;
    const options = membershipTypes
      .map((t) => `<option value="${t.id}" ${t.id === selectedId ? "selected" : ""}>${escapeHtml(
        `${t.name} — ${describeDuration(t.duration_unit, t.duration_count)} · ${describeClasses(t.class_credits)} · ${formatPrice(t.price)}`,
      )}</option>`)
      .join("");

    return `
      <form data-role="membership-form" style="${SECTION}">
        <h4 style="font-size:14px;">Abono</h4>
        <p style="font-size:13px; margin-top:6px;">${summary}</p>
        <div style="display:grid; grid-template-columns:minmax(220px, 2fr) minmax(150px, 1fr); gap:12px; margin-top:12px;">
          <div>
            <label for="member-membership-type" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Tipo de abono</label>
            <select id="member-membership-type" name="membership_type_id" style="${INPUT}">${options}</select>
          </div>
          <div>
            <label for="member-membership-start" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Desde</label>
            <input id="member-membership-start" name="start_date" type="date" required value="${escapeHtml(member.suggested_start_date || "")}" style="${INPUT}">
          </div>
        </div>
        <fieldset style="border:none; display:grid; grid-template-columns:auto minmax(120px, 1fr) minmax(150px, 1fr); gap:12px; align-items:end; margin-top:12px;">
          <legend style="position:absolute; left:-9999px;">Cobro del abono</legend>
          <label style="display:flex; gap:8px; align-items:center; font-size:13px; padding-bottom:9px; cursor:pointer;">
            <input type="checkbox" name="charge" checked style="accent-color:var(--teal); width:16px; height:16px;"> Cobrar ahora
          </label>
          <div>
            <label for="member-membership-amount" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Monto ($)</label>
            <input id="member-membership-amount" name="amount" inputmode="decimal" style="${INPUT}">
            <div data-error-for="amount" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
          <div>
            <label for="member-membership-method" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Medio de pago</label>
            <select id="member-membership-method" name="method" style="${INPUT}">${methodOptions()}</select>
            <div data-error-for="method" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
        </fieldset>
        <div style="display:flex; gap:12px; align-items:center; justify-content:space-between; margin-top:12px; flex-wrap:wrap;">
          <span data-role="membership-preview" style="font-size:12px; color:var(--text-muted);"></span>
          <button type="submit" style="${BTN_PRIMARY}">${current ? "Asignar / renovar" : "Asignar abono"}</button>
        </div>
        <div data-role="membership-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>
        ${extras}
      </form>`;
  }

  /** Abonos que se pueden cobrar: el actual y las renovaciones. */
  function payableContracts(member) {
    return [member.current_contract, ...(member.upcoming_contracts || [])].filter(Boolean);
  }

  function renderPayments(member) {
    const contracts = payableContracts(member);
    const balances = contracts.map((c) => {
      const state = c.balance > 0
        ? `<strong style="color:var(--danger);">debe ${escapeHtml(formatPrice(c.balance))}</strong>`
        : '<strong style="color:var(--success);">pagado</strong>';
      return `<li>${escapeHtml(c.name)} (${escapeHtml(formatIsoDate(c.starts_on))} al ${escapeHtml(formatIsoDate(c.ends_on))}): ${escapeHtml(formatPrice(c.paid))} de ${escapeHtml(formatPrice(c.price))} · ${state}</li>`;
    }).join("");
    const firstDue = contracts.find((c) => c.balance > 0);
    const concepts = contracts
      .map((c) => `<option value="${escapeHtml(c.id)}" ${c === (firstDue || contracts[0]) ? "selected" : ""}>${escapeHtml(`Abono ${c.name} (desde ${formatIsoDate(c.starts_on)})`)}</option>`)
      .join("") + '<option value="">Otro concepto (matrícula, producto...)</option>';
    const history = (member.payments || []).map((p) => `
      <li style="display:flex; gap:10px; justify-content:space-between; align-items:center; padding:6px 0; border-top:1px solid var(--border); ${p.voided ? "opacity:0.55;" : ""}">
        <span style="font-size:13px; ${p.voided ? "text-decoration:line-through;" : ""}">
          ${escapeHtml(formatIsoDate(p.paid_on))} · <strong>${escapeHtml(formatPrice(p.amount))}</strong> · ${escapeHtml(METHOD_LABELS[p.method] || p.method)}
          · ${escapeHtml(p.contract_name ? `Abono ${p.contract_name}` : p.description || "")}
        </span>
        ${p.voided
          ? `<span style="font-size:11px; color:var(--text-muted);">Anulado: ${escapeHtml(p.void_reason)}</span>`
          : !canVoidMovement(p, todayIso()) ? ""
          : `<button type="button" data-void-payment="${escapeHtml(p.id)}" style="${BTN_SECONDARY} padding:5px 10px; font-size:12px;">Anular</button>`}
      </li>`).join("");
    return `
      <form data-role="payment-form" novalidate style="${SECTION}">
        <h4 style="font-size:14px;">Pagos</h4>
        ${balances ? `<ul style="list-style:none; font-size:13px; margin-top:6px; display:grid; gap:4px;">${balances}</ul>` : '<p style="font-size:13px; color:var(--text-muted); margin-top:6px;">Sin abonos para cobrar.</p>'}
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-top:12px;">
          <div style="grid-column:span 2;">
            <label for="payment-contract" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Concepto</label>
            <select id="payment-contract" name="contract_id" style="${INPUT}">${concepts}</select>
          </div>
          <div data-role="payment-description" style="grid-column:span 2; display:none;">
            <label for="payment-description" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Descripción</label>
            <input id="payment-description" name="description" maxlength="200" style="${INPUT}">
            <div data-error-for="description" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
          <div>
            <label for="payment-amount" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Monto ($)</label>
            <input id="payment-amount" name="amount" inputmode="decimal" style="${INPUT}">
            <div data-error-for="amount" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
          <div>
            <label for="payment-method" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Medio de pago</label>
            <select id="payment-method" name="method" style="${INPUT}">${methodOptions()}</select>
          </div>
          <div>
            <label for="payment-date" style="display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;">Fecha</label>
            <input id="payment-date" name="paid_on" type="date" max="${todayIso()}" value="${todayIso()}" style="${INPUT}">
            <div data-error-for="paid_on" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
          </div>
        </div>
        <div style="display:flex; justify-content:flex-end; margin-top:12px;"><button type="submit" style="${BTN_PRIMARY}">Registrar pago</button></div>
        <div data-role="payment-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>
        ${history ? `<details style="margin-top:10px;"><summary style="cursor:pointer; font-size:13px;">Historial de pagos (${escapeHtml(member.payments.length)})</summary><ul style="list-style:none; margin-top:6px;">${history}</ul></details>` : ""}
      </form>`;
  }

  function bindPayments(member) {
    const form = dialog.querySelector('[data-role="payment-form"]');
    const message = form.querySelector('[data-role="payment-message"]');
    const contracts = payableContracts(member);
    const say = (text, ok) => {
      message.style.color = ok ? "var(--success)" : "var(--danger)";
      message.textContent = text;
    };
    function syncConcept() {
      const contract = contracts.find((c) => String(c.id) === form.elements.contract_id.value);
      form.querySelector('[data-role="payment-description"]').style.display = contract ? "none" : "";
      form.elements.amount.value = contract && contract.balance > 0 ? amountInputValue(contract.balance) : "";
    }
    form.elements.contract_id.addEventListener("change", syncConcept);
    syncConcept();

    const idempotencyKey = newIdempotencyKey();
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const contractId = form.elements.contract_id.value;
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = await apiCall("/v1/admin/payments", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          member_id: member.id,
          contract_id: contractId ? Number(contractId) : null,
          description: contractId ? "" : form.elements.description.value,
          amount: form.elements.amount.value,
          method: form.elements.method.value,
          paid_on: form.elements.paid_on.value,
        }),
      });
      submit.disabled = false;
      if (!response?.payment) {
        showFieldErrors(form, response?.fields);
        say(response?.error || "No se pudo registrar el pago.", false);
        return;
      }
      await reloadWith(member.id, "payment-message", `Pago de ${formatPrice(response.payment.amount)} registrado.`);
    });

    form.querySelectorAll("[data-void-payment]").forEach((button) => button.addEventListener("click", async () => {
      const reason = prompt("¿Por qué se anula este pago? (queda registrado)");
      if (reason === null) return;
      if (!reason.trim()) {
        say("Para anular hay que indicar el motivo.", false);
        return;
      }
      button.disabled = true;
      const response = await apiCall(`/v1/admin/payments/${encodeURIComponent(button.dataset.voidPayment)}/void`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      if (!response?.success) {
        button.disabled = false;
        say(response?.error || "No se pudo anular el pago.", false);
        return;
      }
      await reloadWith(member.id, "payment-message", "Pago anulado.");
    }));
  }

  async function reloadWith(memberId, role, text) {
    const response = await apiCall(`/v1/admin/members/${encodeURIComponent(memberId)}`);
    if (!response?.member) return;
    render(response.member);
    onSaved?.();
    const slot = dialog.querySelector(`[data-role="${role}"]`);
    if (slot) {
      slot.style.color = "var(--success)";
      slot.textContent = text;
      slot.scrollIntoView({ block: "nearest" });
    }
  }

  function renderUpcoming(member) {
    return (member.upcoming_contracts || [])
      .map((contract) => {
        const classes = contract.credits_total === null ? "clases libres" : `${contract.credits_left} de ${contract.credits_total} clases`;
        return `
          <div style="display:flex; gap:12px; align-items:center; justify-content:space-between; margin-top:10px; flex-wrap:wrap; font-size:13px;">
            <span>Próximo: <strong>${escapeHtml(contract.name)}</strong> · del ${escapeHtml(formatIsoDate(contract.starts_on))} al ${escapeHtml(formatIsoDate(contract.ends_on))} · ${escapeHtml(classes)}</span>
            <button type="button" data-cancel-contract="${escapeHtml(contract.id)}" style="${BTN_SECONDARY}">Anular</button>
          </div>`;
      })
      .join("");
  }

  function renderFreeze(member) {
    const wrap = "display:flex; gap:10px; align-items:center; margin-top:14px; padding-top:12px; border-top:1px solid var(--border); flex-wrap:wrap; font-size:13px;";
    if (member.plan_status === "frozen") {
      return `<div style="${wrap}"><span style="flex:1;">Congelado: no puede reservar hasta que lo reactives.</span>
        <button type="button" data-plan-action="reactivate" style="${BTN_SECONDARY}">Reactivar</button></div>`;
    }
    if (member.plan_status !== "active" || !member.plan_end_date) return "";
    return `<div style="${wrap}">
        <label for="member-freeze-days" style="flex:1;">Congelar y correr el vencimiento (días)</label>
        <input id="member-freeze-days" type="number" min="1" max="90" value="7" style="${INPUT} width:80px;">
        <button type="button" data-plan-action="freeze" style="${BTN_SECONDARY}">Congelar</button></div>`;
  }

  function bindPlanActions(member) {
    const base = `/v1/admin/members/${encodeURIComponent(member.id)}`;
    async function run(button, path, options, successText) {
      button.disabled = true;
      const response = await apiCall(`${base}${path}`, options);
      button.disabled = false;
      if (response?.member) {
        render(response.member);
        onSaved?.();
      }
      const message = dialog.querySelector('[data-role="membership-message"]');
      if (message) {
        message.style.color = response?.member ? "var(--success)" : "var(--danger)";
        message.textContent = response?.member ? successText : response?.error || "No se pudo completar la acción.";
      }
    }
    dialog.querySelectorAll("[data-cancel-contract]").forEach((button) =>
      button.addEventListener("click", () => {
        if (!confirm("¿Anular esta renovación?")) return;
        run(button, `/contracts/${encodeURIComponent(button.dataset.cancelContract)}`, { method: "DELETE" }, "Renovación anulada.");
      }),
    );
    dialog.querySelector('[data-plan-action="freeze"]')?.addEventListener("click", (event) => {
      const days = Number(dialog.querySelector("#member-freeze-days").value);
      run(event.currentTarget, "/freeze", { method: "POST", body: JSON.stringify({ days }) }, `Abono congelado: el vencimiento se corrió ${days} días.`);
    });
    dialog.querySelector('[data-plan-action="reactivate"]')?.addEventListener("click", (event) =>
      run(event.currentTarget, "/reactivate", { method: "POST" }, "Abono reactivado."),
    );
  }

  function bindMembershipForm(member) {
    const form = dialog.querySelector('[data-role="membership-form"]');
    if (!form) return;
    const preview = form.querySelector('[data-role="membership-preview"]');
    const message = form.querySelector('[data-role="membership-message"]');

    function updatePreview() {
      const type = membershipTypes.find((t) => t.id === Number(form.elements.membership_type_id.value));
      const start = form.elements.start_date.value;
      if (!type || !start) {
        preview.textContent = "";
        return;
      }
      const credits = type.class_credits ? ` con ${describeClasses(type.class_credits)}` : " con clases libres";
      const now = new Date();
      const today = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
      const inForce = member.plan_end_date && member.plan_end_date >= today;
      const effect = !inForce
        ? ""
        : start > member.plan_end_date
          ? " Empieza cuando termina el actual: no pierde días ni clases."
          : " Atención: reemplaza el abono vigente y se pierden sus clases.";
      preview.textContent = `Cubre del ${formatIsoDate(start)} al ${formatIsoDate(periodEnd(start, type.duration_unit, type.duration_count))}${credits}.${effect}`;
    }
    function updateAmount() {
      const type = membershipTypes.find((t) => t.id === Number(form.elements.membership_type_id.value));
      form.elements.amount.value = amountInputValue(type?.price);
    }
    form.elements.charge.addEventListener("change", () => {
      form.elements.amount.disabled = form.elements.method.disabled = !form.elements.charge.checked;
    });
    form.elements.membership_type_id.addEventListener("change", updateAmount);
    updateAmount();
    form.elements.membership_type_id.addEventListener("change", updatePreview);
    form.elements.start_date.addEventListener("input", updatePreview);
    updatePreview();

    // La clave se fija al abrir el formulario: un doble envío no asigna dos veces.
    const idempotencyKey = newIdempotencyKey();
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!form.elements.start_date.value) {
        message.style.color = "var(--danger)";
        message.textContent = "Elegí la fecha de inicio.";
        return;
      }
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = await apiCall(`/v1/admin/members/${encodeURIComponent(member.id)}/membership`, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          membership_type_id: Number(form.elements.membership_type_id.value),
          start_date: form.elements.start_date.value,
          ...(form.elements.charge.checked
            ? { payment: { amount: form.elements.amount.value, method: form.elements.method.value } }
            : {}),
        }),
      });
      submit.disabled = false;
      if (!response?.member) {
        showFieldErrors(form, response?.fields);
        message.style.color = "var(--danger)";
        message.textContent = response?.error || "No se pudo asignar el abono.";
        return;
      }
      render(response.member);
      const newMessage = dialog.querySelector('[data-role="membership-message"]');
      if (newMessage) {
        newMessage.style.color = "var(--success)";
        const last = (response.member.upcoming_contracts || []).at(-1);
        const charged = form.elements.charge.checked ? ` Cobro registrado en ${METHOD_LABELS[form.elements.method.value].toLowerCase()}.` : "";
        newMessage.textContent = `Abono asignado: vence el ${formatIsoDate(last ? last.ends_on : response.member.plan_end_date)}.${charged}`;
      }
      onSaved?.();
    });
  }

  function bindProfileForm(member) {
    const form = dialog.querySelector('[data-role="profile-form"]');
    const message = dialog.querySelector('[data-role="profile-message"]');

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      form.querySelectorAll("[data-error-for]").forEach((el) => (el.textContent = ""));

      // Solo se envían los campos modificados.
      const changes = {};
      FIELDS.forEach((field) => {
        const value = form.elements[field.key].value.trim();
        if (value !== String(member[field.key] ?? "")) changes[field.key] = value;
      });
      const branchValue = form.elements.branch_id?.value;
      if (branchValue && branchValue !== String(member.branch_id ?? "")) changes.branch_id = Number(branchValue);
      if (!Object.keys(changes).length) {
        message.style.color = "var(--text-muted)";
        message.textContent = "No hay cambios para guardar.";
        return;
      }

      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = await apiCall(`/v1/admin/members/${encodeURIComponent(member.id)}`, {
        method: "PATCH",
        body: JSON.stringify(changes),
      });
      submit.disabled = false;

      if (!response?.member) {
        Object.entries(response?.fields || {}).forEach(([key, text]) => {
          const slot = form.querySelector(`[data-error-for="${CSS.escape(key)}"]`);
          if (slot) slot.textContent = text;
        });
        message.style.color = "var(--danger)";
        message.textContent = response?.error || "No se pudieron guardar los cambios.";
        return;
      }
      render(response.member);
      const newMessage = dialog.querySelector('[data-role="profile-message"]');
      newMessage.style.color = "var(--success)";
      newMessage.textContent = "Cambios guardados.";
      onSaved?.();
    });
  }

  function bindPasswordForm(member) {
    const form = dialog.querySelector('[data-role="password-form"]');
    const message = dialog.querySelector('[data-role="password-message"]');
    const input = form.querySelector("#member-new-password");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (input.value.length < 8) {
        message.style.color = "var(--danger)";
        message.textContent = "La contraseña debe tener al menos 8 caracteres.";
        return;
      }
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = await apiCall(`/v1/admin/members/${encodeURIComponent(member.id)}/password`, {
        method: "POST",
        body: JSON.stringify({ password: input.value }),
      });
      submit.disabled = false;
      input.value = "";
      if (!response?.member) {
        message.style.color = "var(--danger)";
        message.textContent = response?.error || "No se pudo asignar la contraseña.";
        return;
      }
      render(response.member);
      const newMessage = dialog.querySelector('[data-role="password-message"]');
      newMessage.style.color = "var(--success)";
      newMessage.textContent = `Listo: ya puede iniciar sesión con ${member.dni ? `su DNI ${member.dni}` : member.email} y esa contraseña.`;
      onSaved?.();
    });
  }

  return { openMemberProfile };
}
