import { escapeHtml } from "../../../core/security/html.js";

const INPUT = "width:100%; padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:7px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const TH = "text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;";
const TD = "padding:10px 8px; font-size:13px; vertical-align:top;";

const UNIT_LABELS = {
  day: ["día", "días"],
  week: ["semana", "semanas"],
  month: ["mes", "meses"],
};

const priceFormat = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS", maximumFractionDigits: 2 });

/** crypto.randomUUID solo existe en contextos seguros (HTTPS/localhost); el servidor puede servirse por HTTP. */
export function newIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Último día incluido en el abono. Espeja period_end() de backend/main_api/membership_types.py
 * (el servidor es quien decide; esto es solo la vista previa).
 * @param {string} startIso aaaa-mm-dd
 * @returns {string} aaaa-mm-dd
 */
export function periodEnd(startIso, unit, count) {
  const [y, m, d] = startIso.split("-").map(Number);
  let end;
  if (unit === "month") {
    const target = new Date(Date.UTC(y, m - 1 + count, 1));
    const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
    end = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), Math.min(d, lastDay)));
    end.setUTCDate(end.getUTCDate() - 1);
  } else {
    end = new Date(Date.UTC(y, m - 1, d));
    end.setUTCDate(end.getUTCDate() + (unit === "week" ? 7 * count : count) - 1);
  }
  return end.toISOString().slice(0, 10);
}

/** aaaa-mm-dd → dd/mm/aaaa, sin pasar por Date (evita el corrimiento de zona horaria). */
export function formatIsoDate(iso) {
  return iso ? iso.split("-").reverse().join("/") : "-";
}

/** "1 mes", "3 meses", "1 día". */
export function describeDuration(unit, count) {
  const [singular, plural] = UNIT_LABELS[unit] || [unit, unit];
  return `${count} ${count === 1 ? singular : plural}`;
}

export function describeClasses(classCredits) {
  if (classCredits === null || classCredits === undefined) return "Libre";
  return `${classCredits} ${classCredits === 1 ? "clase" : "clases"}`;
}

export function formatPrice(price) {
  return priceFormat.format(Number(price || 0));
}

/**
 * Sección "Abonos" del admin: los tipos de abono que ofrece el gimnasio.
 * @param {{ apiCall: Function }} deps
 */
export function createMembershipTypesHandlers({ apiCall }) {
  let types = [];
  let editingId = null;

  function container() {
    return document.getElementById("admin-memberships");
  }

  async function loadMembershipTypes() {
    const root = container();
    if (!root) return;
    root.innerHTML = '<div class="loading">Cargando abonos...</div>';
    const response = await apiCall("/v1/admin/membership-types");
    if (!response?.membership_types) {
      root.innerHTML = `<p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudieron cargar los abonos.")}</p>`;
      return;
    }
    types = response.membership_types;
    editingId = null;
    render();
  }

  function render(message) {
    const root = container();
    const editing = types.find((t) => t.id === editingId) || null;
    root.innerHTML = `
      <div style="display:grid; gap:18px;">
        ${renderForm(editing)}
        ${renderList()}
      </div>`;
    bindForm(editing);
    bindList();
    if (message) showMessage(message.text, message.ok);
  }

  function renderForm(editing) {
    const value = (key, fallback = "") => escapeHtml(editing ? editing[key] ?? fallback : fallback);
    const unit = editing?.duration_unit || "month";
    const unitOptions = Object.entries(UNIT_LABELS)
      .map(([key, [, plural]]) => `<option value="${key}" ${key === unit ? "selected" : ""}>${plural[0].toUpperCase()}${plural.slice(1)}</option>`)
      .join("");
    const field = (key, label, control) => `
      <div>
        <label for="mt-${key}" style="${LABEL}">${label}</label>
        ${control}
        <div data-error-for="${key}" style="color:var(--danger); font-size:11px; margin-top:3px;"></div>
      </div>`;

    return `
      <form data-role="mt-form" novalidate style="padding:16px; border:1px solid var(--border); border-radius:12px; background:var(--card);">
        <h4 style="font-size:14px; margin-bottom:4px;">${editing ? `Editar «${escapeHtml(editing.name)}»` : "Nuevo abono"}</h4>
        <p style="font-size:12px; color:var(--text-muted); margin-bottom:12px;">
          ${editing
            ? "Los cambios de precio, duración o clases se aplican a las próximas asignaciones. Los socios que ya lo tienen conservan su período."
            : "Ej.: «Mensual libre», «2 veces por semana» (8 clases por mes) o «Pase diario»."}
        </p>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:12px;">
          ${field("name", 'Nombre <span style="color:var(--danger);">*</span>', `<input id="mt-name" name="name" maxlength="60" required value="${value("name")}" style="${INPUT}">`)}
          ${field("price", 'Precio ($) <span style="color:var(--danger);">*</span>', `<input id="mt-price" name="price" inputmode="decimal" required value="${value("price")}" style="${INPUT}">`)}
          ${field("duration_count", "Duración", `<input id="mt-duration_count" name="duration_count" type="number" min="1" max="1095" required value="${value("duration_count", "1")}" style="${INPUT}">`)}
          ${field("duration_unit", "Unidad", `<select id="mt-duration_unit" name="duration_unit" style="${INPUT}">${unitOptions}</select>`)}
          ${field("class_credits", "Clases por período", `<input id="mt-class_credits" name="class_credits" type="number" min="1" max="999" placeholder="Vacío = libre" value="${value("class_credits")}" style="${INPUT}">`)}
        </div>
        <div style="margin-top:12px;">
          ${field("description", "Descripción (opcional)", `<textarea id="mt-description" name="description" rows="2" maxlength="500" style="${INPUT} resize:vertical;">${value("description")}</textarea>`)}
        </div>
        <div data-role="mt-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>
        <div style="display:flex; gap:10px; justify-content:flex-end; margin-top:10px;">
          ${editing ? `<button type="button" data-action="cancel-edit" style="${BTN_SECONDARY} padding:9px 14px;">Cancelar</button>` : ""}
          <button type="submit" style="${BTN_PRIMARY}">${editing ? "Guardar cambios" : "Crear abono"}</button>
        </div>
      </form>`;
  }

  function renderList() {
    if (!types.length) {
      return `<p style="color:var(--text-muted); font-size:13px;">Todavía no cargaste abonos. Creá el primero con el formulario de arriba.</p>`;
    }
    const rows = types
      .map((t) => {
        const muted = t.is_active ? "" : "opacity:0.55;";
        const status = t.is_active
          ? '<span style="padding:3px 9px; border-radius:999px; background:rgba(78,205,196,0.15); color:var(--success); font-size:11px; font-weight:700;">Activo</span>'
          : '<span style="padding:3px 9px; border-radius:999px; background:var(--bg3); color:var(--text-muted); font-size:11px; font-weight:700;">Desactivado</span>';
        const deleteButton = t.members_count
          ? ""
          : `<button type="button" data-action="delete" data-id="${t.id}" style="${BTN_SECONDARY} color:var(--danger);">Eliminar</button>`;
        return `
          <tr style="border-bottom:1px solid var(--border);">
            <td style="${TD} ${muted}">
              <div style="font-weight:600;">${escapeHtml(t.name)}</div>
              ${t.description ? `<div style="font-size:12px; color:var(--text-muted); margin-top:2px;">${escapeHtml(t.description)}</div>` : ""}
            </td>
            <td style="${TD} ${muted}">${escapeHtml(describeDuration(t.duration_unit, t.duration_count))}</td>
            <td style="${TD} ${muted}">${escapeHtml(describeClasses(t.class_credits))}</td>
            <td style="${TD} ${muted} text-align:right; white-space:nowrap;">${escapeHtml(formatPrice(t.price))}</td>
            <td style="${TD} ${muted} text-align:center;">${escapeHtml(t.members_count)}</td>
            <td style="${TD}">${status}</td>
            <td style="${TD} text-align:right; white-space:nowrap;">
              <button type="button" data-action="edit" data-id="${t.id}" style="${BTN_SECONDARY}">Editar</button>
              <button type="button" data-action="toggle" data-id="${t.id}" style="${BTN_SECONDARY}">${t.is_active ? "Desactivar" : "Activar"}</button>
              ${deleteButton}
            </td>
          </tr>`;
      })
      .join("");
    return `
      <div style="overflow-x:auto;">
        <table style="width:100%; border-collapse:collapse;">
          <thead>
            <tr style="border-bottom:1px solid var(--border);">
              <th style="${TH}">Abono</th>
              <th style="${TH}">Duración</th>
              <th style="${TH}">Clases</th>
              <th style="${TH} text-align:right;">Precio</th>
              <th style="${TH} text-align:center;">Socios</th>
              <th style="${TH}">Estado</th>
              <th style="${TH}"><span style="position:absolute; left:-9999px;">Acciones</span></th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <div data-role="mt-list-message" role="status" aria-live="polite" style="font-size:13px; margin-top:8px;"></div>`;
  }

  function showMessage(text, ok, role = "mt-message") {
    const slot = container().querySelector(`[data-role="${role}"]`);
    if (!slot) return;
    slot.style.color = ok ? "var(--success)" : "var(--danger)";
    slot.textContent = text;
  }

  function bindForm(editing) {
    const form = container().querySelector('[data-role="mt-form"]');
    form.querySelector('[data-action="cancel-edit"]')?.addEventListener("click", () => {
      editingId = null;
      render();
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      form.querySelectorAll("[data-error-for]").forEach((el) => (el.textContent = ""));
      const body = {
        name: form.elements.name.value,
        price: form.elements.price.value,
        duration_count: form.elements.duration_count.value,
        duration_unit: form.elements.duration_unit.value,
        class_credits: form.elements.class_credits.value,
        description: form.elements.description.value,
      };

      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = editing
        ? await apiCall(`/v1/admin/membership-types/${encodeURIComponent(editing.id)}`, { method: "PATCH", body: JSON.stringify(body) })
        : await apiCall("/v1/admin/membership-types", {
            method: "POST",
            body: JSON.stringify(body),
            headers: { "Idempotency-Key": newIdempotencyKey() },
          });
      submit.disabled = false;

      if (!response?.membership_type) {
        Object.entries(response?.fields || {}).forEach(([key, text]) => {
          const slot = form.querySelector(`[data-error-for="${CSS.escape(key)}"]`);
          if (slot) slot.textContent = text;
        });
        showMessage(response?.error || "No se pudo guardar el abono.", false);
        return;
      }
      await reload({ text: editing ? "Abono actualizado." : `Abono «${response.membership_type.name}» creado.`, ok: true });
    });
  }

  function bindList() {
    container().querySelectorAll("[data-action][data-id]").forEach((button) => {
      button.addEventListener("click", async () => {
        const type = types.find((t) => t.id === Number(button.dataset.id));
        if (!type) return;
        const action = button.dataset.action;

        if (action === "edit") {
          editingId = type.id;
          render();
          container().querySelector("#mt-name")?.focus();
          return;
        }

        let response;
        if (action === "toggle") {
          response = await apiCall(`/v1/admin/membership-types/${encodeURIComponent(type.id)}`, {
            method: "PATCH",
            body: JSON.stringify({ is_active: !type.is_active }),
          });
        } else if (action === "delete") {
          if (!confirm(`¿Eliminar el abono "${type.name}"?`)) return;
          response = await apiCall(`/v1/admin/membership-types/${encodeURIComponent(type.id)}`, { method: "DELETE" });
        }
        if (!response?.success) {
          showMessage(response?.error || "No se pudo completar la acción.", false, "mt-list-message");
          return;
        }
        await reload();
      });
    });
  }

  async function reload(message) {
    const response = await apiCall("/v1/admin/membership-types");
    types = response?.membership_types || types;
    editingId = null;
    render(message);
  }

  return { loadMembershipTypes };
}
