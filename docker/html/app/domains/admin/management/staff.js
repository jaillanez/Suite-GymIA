import { escapeHtml } from "../../../core/security/html.js";
import { newIdempotencyKey } from "./membership-types.js";
import { showFieldErrors } from "./payment-fields.js";

const INPUT = "width:100%; padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:7px 11px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";
const ERROR = "display:block; min-height:14px; font-size:11px; color:var(--danger); margin-top:2px;";
const TD = "padding:9px 8px; font-size:13px; border-top:1px solid var(--border); vertical-align:middle;";

function field(name, label, type = "text", extra = "") {
  return `
    <label style="display:block;">
      <span style="${LABEL}">${label}</span>
      <input name="${name}" type="${type}" ${extra} style="${INPUT}">
      <span data-error-for="${name}" style="${ERROR}"></span>
    </label>`;
}

/**
 * Sección "Equipo": usuarios de recepción del gimnasio (turnos, alumnos, cobros y caja, sin configuración).
 * @param {{ apiCall: Function }} deps
 */
export function createStaffHandlers({ apiCall }) {
  let staff = [];
  let branches = [];
  let editingId = null;
  let createKey = newIdempotencyKey();

  const root = () => document.getElementById("admin-staff");

  async function loadAdminStaff() {
    if (!root()) return;
    root().innerHTML = '<div class="loading">Cargando equipo...</div>';
    const [staffResponse, branchesResponse] = await Promise.all([
      apiCall("/v1/admin/staff"),
      apiCall("/v1/admin/branches"),
    ]);
    if (!staffResponse?.staff) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(staffResponse?.error || "No se pudo cargar el equipo.")}</p>`;
      return;
    }
    staff = staffResponse.staff;
    branches = (branchesResponse?.branches || []).filter((b) => b.is_active !== false);
    render();
  }

  function branchSelect(selected) {
    if (!branches.length) return "";
    const options = branches
      .map((b) => `<option value="${escapeHtml(b.id)}" ${String(b.id) === String(selected ?? "") ? "selected" : ""}>${escapeHtml(b.name)}</option>`)
      .join("");
    return `
      <label style="display:block;">
        <span style="${LABEL}">Sucursal</span>
        <select name="branch_id" style="${INPUT}">
          <option value="">Todas las sucursales</option>${options}
        </select>
        <span data-error-for="branch_id" style="${ERROR}"></span>
      </label>`;
  }

  function renderRow(user) {
    const name = `${user.name} ${user.last_name || ""}`.trim();
    if (user.id === editingId) {
      return `
        <tr><td colspan="5" style="${TD}">
          <form data-role="edit-form" data-id="${escapeHtml(user.id)}" novalidate style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px; align-items:start;">
            ${field("name", "Nombre", "text", `value="${escapeHtml(user.name)}" required`)}
            ${field("last_name", "Apellido", "text", `value="${escapeHtml(user.last_name || "")}"`)}
            ${field("email", "Email (para entrar)", "email", `value="${escapeHtml(user.email || "")}" required`)}
            ${field("phone", "Celular", "tel", `value="${escapeHtml(user.phone || "")}"`)}
            ${branchSelect(user.branch_id)}
            ${field("password", "Nueva contraseña (opcional)", "password", 'autocomplete="new-password" placeholder="Dejar vacío para no cambiarla"')}
            <div style="grid-column:1/-1; display:flex; gap:8px; justify-content:flex-end;">
              <button type="button" data-cancel-edit style="${BTN_SECONDARY}">Cancelar</button>
              <button type="submit" style="${BTN_PRIMARY}">Guardar</button>
            </div>
          </form>
        </td></tr>`;
    }
    return `
      <tr style="${user.active ? "" : "opacity:0.55;"}">
        <td style="${TD}"><strong>${escapeHtml(name)}</strong>${user.phone ? `<div style="font-size:11px; color:var(--text-muted);">${escapeHtml(user.phone)}</div>` : ""}</td>
        <td style="${TD}">${escapeHtml(user.email || "-")}</td>
        ${branches.length ? `<td style="${TD}">${escapeHtml(user.branch_name || "Todas")}</td>` : ""}
        <td style="${TD}">${user.active
          ? '<span style="color:var(--success); font-weight:700; font-size:12px;">Con acceso</span>'
          : '<span style="color:var(--danger); font-weight:700; font-size:12px;">Sin acceso</span>'}</td>
        <td style="${TD} text-align:right; white-space:nowrap;">
          <button type="button" data-edit="${escapeHtml(user.id)}" style="${BTN_SECONDARY}">Editar</button>
          <button type="button" data-toggle="${escapeHtml(user.id)}" data-active="${user.active ? "1" : "0"}" style="${BTN_SECONDARY}">${user.active ? "Quitar acceso" : "Dar acceso"}</button>
        </td>
      </tr>`;
  }

  function render(message) {
    const rows = staff.map(renderRow).join("");
    root().innerHTML = `
      <div style="display:grid; gap:18px;">
        <p style="font-size:13px; color:var(--text-muted);">
          Recepción maneja <strong>Clientes</strong> (ficha, abonos y cobros), <strong>Turnos</strong> y <strong>Caja</strong>.
          No ve el panel con números ni cambia la configuración, las clases o los tipos de abono.
          ${branches.length ? "Si le asignás una sucursal, solo ve los alumnos, las clases y la caja de esa sucursal." : ""}
          Solo puede anular los cobros que cargó ese mismo día.
        </p>
        <div data-role="message" role="status" aria-live="polite" style="font-size:13px;"></div>
        ${staff.length ? `
          <table style="width:100%; border-collapse:collapse;">
            <thead><tr>
              <th style="text-align:left; padding:8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Nombre</th>
              <th style="text-align:left; padding:8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Email</th>
              ${branches.length ? '<th style="text-align:left; padding:8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Sucursal</th>' : ""}
              <th style="text-align:left; padding:8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
              <th></th>
            </tr></thead>
            <tbody>${rows}</tbody>
          </table>` : '<p style="font-size:13px; color:var(--text-muted);">Todavía no hay usuarios de recepción.</p>'}
        <form data-role="create-form" novalidate style="padding:14px; background:var(--bg3); border:1px solid var(--border); border-radius:12px;">
          <h4 style="font-size:14px; margin-bottom:10px;">Nuevo usuario de recepción</h4>
          <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px; align-items:start;">
            ${field("name", "Nombre", "text", "required")}
            ${field("last_name", "Apellido")}
            ${field("email", "Email (para entrar)", "email", "required")}
            ${field("phone", "Celular", "tel")}
            ${branchSelect("")}
            ${field("password", "Contraseña (mín. 8)", "password", 'autocomplete="new-password" required')}
          </div>
          <div style="display:flex; justify-content:flex-end; margin-top:6px;">
            <button type="submit" style="${BTN_PRIMARY}">Crear usuario</button>
          </div>
        </form>
      </div>`;
    bind();
    if (message) showMessage(message.text, message.ok);
  }

  function showMessage(text, ok) {
    const slot = root().querySelector('[data-role="message"]');
    if (!slot) return;
    slot.textContent = text;
    slot.style.color = ok ? "var(--success)" : "var(--danger)";
  }

  function formValues(form) {
    const values = {};
    ["name", "last_name", "email", "phone", "password"].forEach((key) => {
      if (form.elements[key]) values[key] = form.elements[key].value.trim();
    });
    if (form.elements.branch_id) values.branch_id = form.elements.branch_id.value ? Number(form.elements.branch_id.value) : null;
    return values;
  }

  async function reload(message) {
    const response = await apiCall("/v1/admin/staff");
    if (response?.staff) staff = response.staff;
    render(message);
  }

  function bind() {
    const createForm = root().querySelector('[data-role="create-form"]');
    createForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = createForm.querySelector('button[type="submit"]');
      button.disabled = true;
      const response = await apiCall("/v1/admin/staff", {
        method: "POST",
        headers: { "Idempotency-Key": createKey },
        body: JSON.stringify(formValues(createForm)),
      });
      button.disabled = false;
      if (!response?.success) {
        showFieldErrors(createForm, response?.fields);
        showMessage(response?.error || "No se pudo crear el usuario.", false);
        return;
      }
      createKey = newIdempotencyKey();
      await reload({ text: `Listo: ${response.staff.name} ya puede entrar con su email y la contraseña que cargaste.`, ok: true });
    });

    root().querySelectorAll("[data-edit]").forEach((button) => button.addEventListener("click", () => {
      editingId = Number(button.dataset.edit);
      render();
    }));
    root().querySelector("[data-cancel-edit]")?.addEventListener("click", () => {
      editingId = null;
      render();
    });

    const editForm = root().querySelector('[data-role="edit-form"]');
    editForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = formValues(editForm);
      if (!values.password) delete values.password;
      const response = await apiCall(`/v1/admin/staff/${encodeURIComponent(editForm.dataset.id)}`, {
        method: "PATCH",
        body: JSON.stringify(values),
      });
      if (!response?.success) {
        showFieldErrors(editForm, response?.fields);
        showMessage(response?.error || "No se pudieron guardar los cambios.", false);
        return;
      }
      editingId = null;
      await reload({ text: "Cambios guardados.", ok: true });
    });

    root().querySelectorAll("[data-toggle]").forEach((button) => button.addEventListener("click", async () => {
      const active = button.dataset.active === "1";
      const user = staff.find((item) => String(item.id) === button.dataset.toggle);
      if (active && !confirm(`¿Quitarle el acceso a ${user?.name || "este usuario"}? No va a poder entrar hasta que se lo vuelvas a dar.`)) return;
      const response = await apiCall(`/v1/admin/staff/${encodeURIComponent(button.dataset.toggle)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !active }),
      });
      await reload(response?.success
        ? { text: active ? "Acceso quitado." : "Acceso habilitado.", ok: true }
        : { text: response?.error || "No se pudo cambiar el acceso.", ok: false });
    }));
  }

  return { loadAdminStaff };
}
