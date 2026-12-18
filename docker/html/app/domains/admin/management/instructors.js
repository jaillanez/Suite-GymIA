import { escapeHtml } from "../../../core/security/html.js";
import { isStaffUser } from "../../../core/auth/current-user.js";
import { avatar } from "./visual.js";

const INPUT = "padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";
const CHIP = "display:inline-block; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600;";

/**
 * Sección «Profesores»: ficha de cada profe con especialidades y una presentación corta. Se une a sus clases por
 * nombre y las especialidades se muestran en la página de reservas.
 * @param {{ apiCall: Function }} deps
 */
export function createInstructorsHandlers({ apiCall }) {
  let data = null;
  let editing = null; // id en edición, "new" o el nombre de una clase sin ficha
  const root = () => document.getElementById("admin-instructors");

  async function loadAdminInstructors(message) {
    if (!root()) return;
    if (!data) root().innerHTML = '<div class="loading">Cargando profesores...</div>';
    data = await apiCall("/v1/admin/instructors");
    if (!data?.instructors) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(data?.error || "No se pudieron cargar los profesores.")}</p>`;
      data = null;
      return;
    }
    render(message);
  }

  function chips(list, selected = true) {
    return list.map((item) => `<span style="${CHIP} background:${selected ? "rgba(26,95,102,0.12)" : "var(--bg3)"}; color:var(--teal);">${escapeHtml(item)}</span>`).join(" ");
  }

  function form(instructor) {
    const chosen = new Set((instructor?.specialties || []).map((s) => s.toLowerCase()));
    const extra = (instructor?.specialties || []).filter((s) => !data.suggested_specialties.some((x) => x.toLowerCase() === s.toLowerCase()));
    const options = [...data.suggested_specialties, ...extra];
    return `
      <form data-role="form" style="display:grid; gap:12px; padding:14px; border:1px solid var(--teal); border-radius:12px; background:var(--card);">
        <div><label for="instructor-name" style="${LABEL}">Nombre (como figura en las clases)</label>
          <input id="instructor-name" required maxlength="100" value="${escapeHtml(instructor?.name || "")}" style="${INPUT} width:100%;"></div>
        <fieldset style="border:none; padding:0; margin:0;">
          <legend style="${LABEL}">Especialidades (hasta 6)</legend>
          <div style="display:flex; flex-wrap:wrap; gap:8px;">
            ${options.map((opt, i) => `
              <label style="display:inline-flex; gap:6px; align-items:center; padding:6px 10px; border:1px solid var(--border); border-radius:999px; font-size:13px; cursor:pointer;">
                <input type="checkbox" name="specialty" value="${escapeHtml(opt)}" ${chosen.has(opt.toLowerCase()) ? "checked" : ""} id="spec-${i}"> ${escapeHtml(opt)}
              </label>`).join("")}
          </div>
          <input id="instructor-other" maxlength="30" placeholder="Otra especialidad (opcional)" style="${INPUT} margin-top:8px; width:100%; max-width:320px;">
        </fieldset>
        <div><label for="instructor-bio" style="${LABEL}">Presentación corta (la ven las alumnas)</label>
          <textarea id="instructor-bio" maxlength="240" rows="2" placeholder="Ej.: Kinesióloga, 10 años dando reformer. Especialista en espalda." style="${INPUT} width:100%; resize:vertical;">${escapeHtml(instructor?.bio || "")}</textarea></div>
        ${instructor?.id ? `<label style="font-size:13px; display:flex; gap:8px; align-items:center;"><input type="checkbox" id="instructor-rename" checked> Si cambio el nombre, cambiarlo también en sus clases y horarios</label>` : ""}
        <div data-role="form-error" role="alert" style="color:var(--danger); font-size:13px;"></div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button type="submit" style="${BTN_PRIMARY}">Guardar</button>
          <button type="button" data-action="cancel" style="${BTN_SECONDARY}">Cancelar</button>
        </div>
      </form>`;
  }

  function render(message) {
    const canEdit = !isStaffUser();
    const { instructors, without_profile: withoutProfile } = data;
    const card = (i) => editing === i.id ? form(i) : `
      <div style="display:flex; gap:12px; align-items:flex-start; padding:14px; border:1px solid var(--border); border-radius:12px; background:var(--card); ${i.is_active ? "" : "opacity:0.6;"}">
        ${avatar(i.name, 44)}
        <div style="flex:1; min-width:0;">
          <div style="font-weight:700; font-size:15px;">${escapeHtml(i.name)}${i.is_active ? "" : ' <span style="font-size:12px; color:var(--text-muted);">(oculto)</span>'}</div>
          <div style="font-size:12px; color:var(--text-muted); margin:2px 0 6px;">${i.upcoming_classes ? `${i.upcoming_classes} ${i.upcoming_classes === 1 ? "clase" : "clases"} en los próximos 7 días` : "Sin clases en los próximos 7 días"}</div>
          ${i.specialties.length ? `<div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px;">${chips(i.specialties)}</div>` : '<div style="font-size:12px; color:var(--orange); margin-bottom:6px;">Sin especialidades cargadas</div>'}
          ${i.bio ? `<div style="font-size:13px;">${escapeHtml(i.bio)}</div>` : ""}
        </div>
        ${canEdit ? `<div style="display:flex; flex-direction:column; gap:6px;">
          <button type="button" data-edit="${Number(i.id)}" style="${BTN_SECONDARY}">Editar</button>
          <button type="button" data-toggle="${Number(i.id)}" style="${BTN_SECONDARY}">${i.is_active ? "Ocultar" : "Mostrar"}</button>
        </div>` : ""}
      </div>`;

    root().innerHTML = `
      <p style="font-size:13px; color:var(--text-muted); margin-bottom:12px;">
        Cargá en qué se especializa cada profe. Las alumnas lo ven en la página de reservas, junto a cada clase.
      </p>
      <div data-role="msg" role="status" aria-live="polite" style="font-size:13px; margin-bottom:10px;"></div>
      ${canEdit && withoutProfile.length ? `
        <div style="padding:12px; border-radius:10px; background:var(--bg3); margin-bottom:14px;">
          <div style="font-size:13px; font-weight:700; margin-bottom:8px;">Profes de tus clases sin ficha</div>
          <div style="display:flex; flex-wrap:wrap; gap:8px;">
            ${withoutProfile.map((name) => `<button type="button" data-create="${escapeHtml(name)}" style="${BTN_SECONDARY} background:var(--card);">+ ${escapeHtml(name)}</button>`).join("")}
          </div>
        </div>` : ""}
      ${canEdit ? (editing === "new" || typeof editing === "string" ? form({ name: editing === "new" ? "" : editing, specialties: [], bio: "" })
        : `<button type="button" data-action="new" style="${BTN_PRIMARY} margin-bottom:14px;">+ Agregar profesor</button>`) : ""}
      <div style="display:grid; gap:10px; margin-top:12px;">
        ${instructors.length ? instructors.map(card).join("") : '<p style="font-size:13px; color:var(--text-muted);">Todavía no hay fichas de profesores.</p>'}
      </div>`;
    bind();
    if (message) {
      const msg = root().querySelector('[data-role="msg"]');
      msg.style.color = message.ok ? "var(--success)" : "var(--danger)";
      msg.textContent = message.text;
    }
  }

  function bind() {
    root().querySelector('[data-action="new"]')?.addEventListener("click", () => { editing = "new"; render(); focusName(); });
    root().querySelectorAll("[data-create]").forEach((b) => b.addEventListener("click", () => { editing = b.dataset.create; render(); focusName(); }));
    root().querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => { editing = Number(b.dataset.edit); render(); focusName(); }));
    root().querySelectorAll("[data-toggle]").forEach((b) => b.addEventListener("click", () => toggle(Number(b.dataset.toggle))));
    root().querySelector('[data-action="cancel"]')?.addEventListener("click", () => { editing = null; render(); });
    root().querySelector('[data-role="form"]')?.addEventListener("submit", save);
  }

  function focusName() {
    root().querySelector("#instructor-name")?.focus();
  }

  async function save(event) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const specialties = [...formEl.querySelectorAll('input[name="specialty"]:checked')].map((c) => c.value);
    const other = formEl.querySelector("#instructor-other").value.trim();
    if (other) specialties.push(other);
    const body = {
      name: formEl.querySelector("#instructor-name").value,
      bio: formEl.querySelector("#instructor-bio").value,
      specialties,
      rename_classes: formEl.querySelector("#instructor-rename")?.checked ?? false,
    };
    const isEdit = typeof editing === "number";
    formEl.querySelector('button[type="submit"]').disabled = true;
    const response = await apiCall(isEdit ? `/v1/admin/instructors/${editing}` : "/v1/admin/instructors", {
      method: isEdit ? "PUT" : "POST",
      body: JSON.stringify(body),
    });
    if (!response?.success) {
      formEl.querySelector('button[type="submit"]').disabled = false;
      formEl.querySelector('[data-role="form-error"]').textContent = response?.error || "No se pudo guardar.";
      return;
    }
    editing = null;
    const renamed = response.renamed_classes ? ` También se cambió el nombre en ${response.renamed_classes} clases y horarios.` : "";
    await loadAdminInstructors({ ok: true, text: `Ficha de ${response.instructor.name} guardada.${renamed}` });
  }

  async function toggle(id) {
    const instructor = data.instructors.find((i) => i.id === id);
    const response = await apiCall(`/v1/admin/instructors/${id}`, {
      method: "PUT",
      body: JSON.stringify({ ...instructor, is_active: !instructor.is_active, rename_classes: false }),
    });
    await loadAdminInstructors(response?.success
      ? { ok: true, text: instructor.is_active ? `${instructor.name} ya no se muestra en la página de reservas.` : `${instructor.name} vuelve a mostrarse.` }
      : { ok: false, text: response?.error || "No se pudo cambiar." });
  }

  return { loadAdminInstructors };
}
