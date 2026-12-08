import { escapeHtml } from "../../../core/security/html.js";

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
  { key: "plan", label: "Abono", type: "text" },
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

    const response = await apiCall(`/v1/admin/members/${encodeURIComponent(memberId)}`);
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

    const fieldInputs = FIELDS.map((field) => {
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

    const accessText = member.app_access_enabled
      ? "Puede iniciar sesión en la app con su email."
      : member.email
        ? "Todavía no puede entrar a la app: asignale una contraseña."
        : "Sin acceso a la app: cargá un email y asignale una contraseña.";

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

        <form data-role="password-form" style="${SECTION}">
          <h4 style="font-size:14px;">Acceso a la app</h4>
          <p style="font-size:12px; color:var(--text-muted); margin-top:4px;">${accessText}</p>
          <div style="display:flex; gap:10px; margin-top:10px; flex-wrap:wrap;">
            <label for="member-new-password" style="position:absolute; left:-9999px;">Nueva contraseña</label>
            <input id="member-new-password" type="password" autocomplete="new-password" minlength="8" placeholder="Nueva contraseña (mín. 8 caracteres)" ${
              member.email ? "" : "disabled"
            } style="${INPUT} flex:1; min-width:220px;">
            <button type="submit" ${member.email ? "" : "disabled"} style="${BTN_PRIMARY}${member.email ? "" : " opacity:0.5; cursor:not-allowed;"}">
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
    box.querySelector("#member-field-name")?.focus();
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
      newMessage.textContent = `Listo: ${member.email} ya puede iniciar sesión con esa contraseña.`;
      onSaved?.();
    });
  }

  return { openMemberProfile };
}
