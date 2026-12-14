import { escapeHtml } from '../../../core/security/html.js';

const INPUT = 'padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px; min-width:0;';
const BTN = 'padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;';

const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

/** Alta, edición y baja de sucursales dentro de Config. Gimnasio. */
export function createBranchesSectionHandlers({ apiCall }) {
  let data = { branches: [], unassigned: { members: 0, classes: 0 } };
  let editingId = null;

  const root = () => document.getElementById('gym-branches');

  async function loadBranches(message, ok = true) {
    if (!root()) return;
    const response = await apiCall('/v1/admin/branches');
    if (!response?.branches) {
      root().innerHTML = `<p style="font-size:13px; color:var(--text-muted);">${escapeHtml(response?.error || 'No se pudieron cargar las sucursales.')}</p>`;
      return;
    }
    data = response;
    render(message, ok);
  }

  function render(message = '', ok = true) {
    const { branches, unassigned } = data;
    const editing = branches.find((b) => b.id === editingId);
    const rows = branches.map((b) => `
      <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; padding:10px 0; border-bottom:1px solid var(--border);">
        <div style="flex:1; min-width:180px;">
          <strong style="font-size:14px;">${escapeHtml(b.name)}</strong>
          <div style="font-size:12px; color:var(--text-muted);">${b.address ? `${escapeHtml(b.address)} · ` : ''}${escapeHtml(plural(b.members_count, 'alumno', 'alumnos'))} · ${escapeHtml(plural(b.upcoming_classes, 'clase próxima', 'clases próximas'))}</div>
        </div>
        <button type="button" data-action="edit" data-id="${b.id}" style="${BTN}">Editar</button>
        <button type="button" data-action="delete" data-id="${b.id}" style="${BTN} color:var(--danger);">Eliminar</button>
      </div>`).join('');

    const options = branches.map((b) => `<option value="${b.id}">${escapeHtml(b.name)}</option>`).join('');
    const pending = branches.length
      ? [['members', unassigned.members, 'alumno', 'alumnos'], ['classes', unassigned.classes, 'clase próxima', 'clases próximas']]
          .filter(([, count]) => count)
          .map(([target, count, one, many]) => `
            <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:12px; font-size:13px;">
              <span style="flex:1; min-width:180px;">${escapeHtml(plural(count, one, many))} sin sucursal</span>
              <select data-assign-select="${target}" aria-label="Sucursal de destino" style="${INPUT}">${options}</select>
              <button type="button" data-action="assign" data-target="${target}" style="${BTN}">Asignar a todos</button>
            </div>`).join('')
      : '';

    root().innerHTML = `
      ${rows || '<p style="font-size:13px; color:var(--text-muted);">Sin sucursales: todos los alumnos ven todas las clases.</p>'}
      ${pending}
      <form data-role="branch-form" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(160px, 1fr)); gap:10px; margin-top:14px;">
        <input name="name" maxlength="60" required placeholder="Nombre (ej.: Capital)" aria-label="Nombre de la sucursal" value="${escapeHtml(editing?.name || '')}" style="${INPUT}">
        <input name="address" maxlength="255" placeholder="Dirección (opcional)" aria-label="Dirección de la sucursal" value="${escapeHtml(editing?.address || '')}" style="${INPUT}">
        <div style="display:flex; gap:8px;">
          <button type="submit" style="${BTN} background:var(--teal); color:#fff; border:none; font-size:13px;">${editing ? 'Guardar' : 'Agregar sucursal'}</button>
          ${editing ? `<button type="button" data-action="cancel" style="${BTN}">Cancelar</button>` : ''}
        </div>
      </form>
      <div role="status" aria-live="polite" style="font-size:13px; margin-top:8px; color:${ok ? 'var(--success)' : 'var(--danger)'};">${escapeHtml(message)}</div>`;
    bind(editing);
  }

  function bind(editing) {
    root().querySelector('[data-role="branch-form"]').addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      const response = await apiCall(`/v1/admin/branches${editing ? `/${editing.id}` : ''}`, {
        method: editing ? 'PATCH' : 'POST',
        body: JSON.stringify({ name: form.elements.name.value, address: form.elements.address.value }),
      });
      submit.disabled = false;
      if (!response?.success) {
        const status = root().querySelector('[role="status"]');
        status.style.color = 'var(--danger)';
        status.textContent = response?.error || 'No se pudo guardar la sucursal.';
        return;
      }
      editingId = null;
      await loadBranches(editing ? 'Sucursal actualizada.' : 'Sucursal agregada.');
    });

    root().querySelectorAll('[data-action]').forEach((button) => button.addEventListener('click', async () => {
      const { action, id, target } = button.dataset;
      if (action === 'edit' || action === 'cancel') {
        editingId = action === 'edit' ? Number(id) : null;
        render();
        root().querySelector('input[name="name"]').focus();
        return;
      }
      let response;
      let done;
      if (action === 'delete') {
        const branch = data.branches.find((b) => b.id === Number(id));
        if (!confirm(`¿Eliminar la sucursal "${branch.name}"?`)) return;
        response = await apiCall(`/v1/admin/branches/${id}`, { method: 'DELETE' });
        done = 'Sucursal eliminada.';
      } else {
        const select = root().querySelector(`[data-assign-select="${target}"]`);
        const label = target === 'members' ? 'todos los alumnos' : 'todas las clases';
        if (!confirm(`¿Asignar ${label} sin sucursal a "${select.selectedOptions[0].textContent}"?`)) return;
        response = await apiCall(`/v1/admin/branches/${select.value}/assign-unassigned`, { method: 'POST', body: JSON.stringify({ target }) });
        done = 'Asignación lista.';
      }
      await loadBranches(response?.success ? done : response?.error || 'No se pudo completar la acción.', Boolean(response?.success));
    }));
  }

  return { loadBranches };
}
