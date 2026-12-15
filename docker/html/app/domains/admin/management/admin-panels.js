import { describeAffected } from "./class-bookings.js";
import { escapeHtml } from "../../../core/security/html.js";
import { isStaffUser, staffBranchId } from "../../../core/auth/current-user.js";
import { mountMemberImport } from "./member-import.js";
import { createMemberProfileHandlers } from "./member-profile.js";

/**
 * @param {{ apiCall: Function, formatDate: Function, navigate?: (page: string) => void }} deps
 *   navigate: lo provee el dashboard para abrir otra sección (tarjetas del Panel Admin).
 */
export function createAdminPanelsHandlers({ apiCall, formatDate, navigate }) {
  async function fetchUpcomingSessions() {
    const data = await apiCall('/v1/operations/class-sessions?limit=300');
    return data?.sessions || [];
  }

  function collapseRecurringSessions(sessions) {
    const byRecurrence = new Map();
    const singles = [];

    (sessions || []).forEach((session) => {
      const recurrenceId = session?.recurrence_id;
      if (!recurrenceId) {
        singles.push({ ...session, _seriesCount: 1, _isSeries: false });
        return;
      }

      const key = Number(recurrenceId);
      const current = byRecurrence.get(key);
      if (!current) {
        byRecurrence.set(key, { session, count: 1 });
        return;
      }

      current.count += 1;
      const currentDate = new Date(current.session.starts_at);
      const nextDate = new Date(session.starts_at);
      if (nextDate.getTime() < currentDate.getTime()) {
        current.session = session;
      }
    });

    const recurring = Array.from(byRecurrence.values()).map(({ session, count }) => ({
      ...session,
      _seriesCount: count,
      _isSeries: true,
    }));

    const all = [...recurring, ...singles];
    all.sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());
    return all;
  }

  let branches = [];
  let classBranchFilter = "";
  let userBranchFilter = "";

  async function loadBranchList() {
    const response = await apiCall("/v1/admin/branches");
    // Recepción de una sucursal solo trabaja con la suya.
    branches = (response?.branches || []).filter((b) => !staffBranchId() || b.id === staffBranchId());
  }

  const branchOptions = () => branches.map((b) => `<option value="${escapeHtml(b.id)}">${escapeHtml(b.name)}</option>`).join("");

  function renderSessionsTable(sessions) {
    if (!sessions.length) {
      return '<p style="color:var(--text-muted); margin-top:12px;">No hay clases creadas todavía.</p>';
    }

    return `
      <table style="width:100%; border-collapse:collapse; margin-top:12px;">
        <thead>
          <tr style="border-bottom:1px solid var(--border);">
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Clase</th>
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Inicio</th>
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Instructor</th>
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Sala</th>
            <th style="text-align:center; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Cupos</th>
            <th style="text-align:center; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Espera</th>
            <th style="text-align:right; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Acciones</th>
          </tr>
        </thead>
        <tbody>
          ${sessions
            .map(
              (session) => `
            <tr style="border-bottom:1px solid var(--border); ${session.is_active === false ? 'opacity:0.6;' : ''}">
              <td style="padding:10px 8px; font-size:13px;">${escapeHtml(session.class_type)}</td>
              <td style="padding:10px 8px; font-size:12px; color:var(--text-muted);">
                ${session.is_active === false ? '<span style="padding:3px 8px; border-radius:999px; border:1px solid rgba(255,107,107,0.35); background:rgba(255,107,107,0.12); color:var(--danger); font-weight:700;">Deshabilitada</span>' : '<span style="padding:3px 8px; border-radius:999px; border:1px solid rgba(78,205,196,0.35); background:rgba(78,205,196,0.12); color:var(--success); font-weight:700;">Activa</span>'}
                ${session.recurrence_id ? `<span style="margin-left:6px; padding:3px 8px; border-radius:999px; border:1px solid rgba(26,95,102,0.25); background:rgba(26,95,102,0.08); color:var(--teal); font-weight:700;">Repite${session._seriesCount ? ` · ${session._seriesCount}` : ''}</span>` : ''}
              </td>
              <td style="padding:10px 8px; font-size:13px; color:var(--text-muted);">${new Date(session.starts_at).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short', hour12: false })}</td>
              <td style="padding:10px 8px; font-size:13px;">${escapeHtml(session.instructor)}</td>
              <td style="padding:10px 8px; font-size:13px;">${escapeHtml(session.room)}${
                branches.length ? `<div style="font-size:11px; color:var(--text-muted);">${escapeHtml(session.branch_name || "Sin sucursal")}</div>` : ""
              }</td>
              <td style="padding:10px 8px; text-align:center; font-size:13px;">
                <span style="padding:4px 10px; background:rgba(78,205,196,0.15); color:var(--success); border-radius:20px; font-size:11px; font-weight:700;">
                  ${escapeHtml(session.spots_available)}/${escapeHtml(session.capacity)}
                </span>
              </td>
              <td style="padding:10px 8px; text-align:center; font-size:13px;">${escapeHtml(session.waitlist_count)}</td>
              <td style="padding:10px 8px; text-align:right; font-size:13px;">
                <button type="button" class="session-edit-btn" data-session-id="${escapeHtml(session.id)}" style="padding:6px 10px; margin-right:6px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Editar</button>
                <button type="button" class="session-duplicate-btn" data-session-id="${escapeHtml(session.id)}" style="padding:6px 10px; margin-right:6px; background:rgba(26,95,102,0.12); border:1px solid rgba(26,95,102,0.35); border-radius:8px; color:var(--teal); cursor:pointer;">Otro día</button>
                <button type="button" class="session-delete-btn" data-session-id="${escapeHtml(session.id)}" style="padding:6px 10px; background:rgba(255,107,107,0.12); border:1px solid rgba(255,107,107,0.35); border-radius:8px; color:var(--danger); cursor:pointer;">${session.recurrence_id ? 'Detener' : 'Eliminar'}</button>
              </td>
            </tr>
          `,
            )
            .join('')}
        </tbody>
      </table>
    `;
  }

  function renderSchedulesContainer(sessions) {
    return `
      <div style="display:grid; gap:20px;">
        <div style="padding:16px; background:var(--bg3); border-radius:12px; border:1px solid var(--border);">
          <h4 id="class-session-form-title" style="font-size:14px; margin-bottom:12px;">Crear nueva clase</h4>
          <form id="create-class-session-form" style="display:grid; gap:10px;">
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
              <input id="new-session-type" type="text" placeholder="Tipo de clase (ej: Spinning)" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
              <input id="new-session-instructor" type="text" placeholder="Instructor" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr 120px; gap:10px;">
              <input id="new-session-start" type="datetime-local" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
              <input id="new-session-room" type="text" placeholder="Sala" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
              <input id="new-session-capacity" type="number" min="1" max="100" value="15" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            </div>
            ${branches.length ? `<select id="new-session-branch" aria-label="Sucursal" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);"><option value="">Seleccionar sucursal</option>${branchOptions()}</select>` : ""}
            <div style="display:flex; flex-wrap:wrap; gap:14px; align-items:center;">
              <label style="display:flex; gap:8px; align-items:center; font-size:12px; color:var(--text-muted); cursor:pointer;">
                <input id="new-session-repeat" type="checkbox" style="accent-color: var(--teal);">
                Repetir todas las semanas
              </label>
              <label style="display:flex; gap:8px; align-items:center; font-size:12px; color:var(--text-muted); cursor:pointer;">
                <input id="new-session-disabled" type="checkbox" style="accent-color: var(--danger);">
                Deshabilitar clase
              </label>
            </div>
            <div id="admin-schedules-message" style="font-size:12px; color:var(--text-muted);"></div>
            <div style="display:flex; gap:8px; justify-content:flex-end;">
              <button type="button" id="cancel-edit-session" style="display:none; padding:10px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Cancelar edición</button>
              <button type="button" id="refresh-sessions" style="padding:10px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Actualizar</button>
              <button type="submit" id="save-session-btn" style="padding:10px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer;">Guardar clase</button>
            </div>
          </form>
        </div>

        <div style="padding:16px; background:var(--bg3); border-radius:12px; border:1px solid var(--border);">
          <h4 style="font-size:14px; margin-bottom:4px;">Agenda con cupos y lista de espera</h4>
          ${branches.length ? `<select id="class-branch-filter" aria-label="Filtrar clases por sucursal" style="margin-top:8px; padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);"><option value="">Todas las sucursales</option>${branchOptions()}</select>` : ""}
          ${renderSessionsTable(sessions)}
        </div>
      </div>
    `;
  }

  async function renderAndBindSchedules(container) {
    const [rawSessions] = await Promise.all([fetchUpcomingSessions(), loadBranchList()]);
    const sessions = collapseRecurringSessions(
      rawSessions.filter((session) => !classBranchFilter || String(session.branch_id) === classBranchFilter),
    );
    container.innerHTML = renderSchedulesContainer(sessions);

    const sessionsById = Object.fromEntries(sessions.map((session) => [Number(session.id), session]));
    let editingSessionId = null;

    const form = document.getElementById('create-class-session-form');
    const message = document.getElementById('admin-schedules-message');
    const refreshButton = document.getElementById('refresh-sessions');
    const saveButton = document.getElementById('save-session-btn');
    const cancelEditButton = document.getElementById('cancel-edit-session');
    const formTitle = document.getElementById('class-session-form-title');

    const classTypeInput = document.getElementById('new-session-type');
    const instructorInput = document.getElementById('new-session-instructor');
    const startsInput = document.getElementById('new-session-start');
    const roomInput = document.getElementById('new-session-room');
    const capacityInput = document.getElementById('new-session-capacity');
    const repeatInput = document.getElementById('new-session-repeat');
    const disabledInput = document.getElementById('new-session-disabled');
    const branchInput = document.getElementById('new-session-branch');
    const branchFilter = document.getElementById('class-branch-filter');
    if (branchFilter) {
      branchFilter.value = classBranchFilter;
      branchFilter.addEventListener('change', async () => {
        classBranchFilter = branchFilter.value;
        await renderAndBindSchedules(container);
      });
    }

    const weekdayOptions = [
      { value: '1', label: 'Lunes' },
      { value: '2', label: 'Martes' },
      { value: '3', label: 'Miércoles' },
      { value: '4', label: 'Jueves' },
      { value: '5', label: 'Viernes' },
      { value: '6', label: 'Sábado' },
      { value: '0', label: 'Domingo' },
    ];

    const pad2 = (n) => String(n).padStart(2, '0');

    const formatIsoLocalNoTz = (date) => {
      return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}T${pad2(date.getHours())}:${pad2(date.getMinutes())}:00`;
    };

    const computeNextStartsAtForWeekday = ({ weekday, timeHHMM }) => {
      const now = new Date();
      const [hh, mm] = String(timeHHMM || '').split(':').map((part) => Number(part));
      if (!Number.isFinite(hh) || !Number.isFinite(mm)) {
        return null;
      }

      const targetWeekday = Number(weekday);
      if (!Number.isFinite(targetWeekday)) {
        return null;
      }

      const todayWeekday = now.getDay();
      let delta = (targetWeekday - todayWeekday + 7) % 7;

      if (delta === 0) {
        const candidate = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hh, mm, 0, 0);
        if (candidate.getTime() <= now.getTime()) {
          delta = 7;
        }
      }

      const result = new Date(now.getFullYear(), now.getMonth(), now.getDate() + delta, hh, mm, 0, 0);
      return formatIsoLocalNoTz(result);
    };

    const openDuplicateOverlay = (sourceSession) => {
      const overlay = document.createElement('div');
      overlay.style.position = 'fixed';
      overlay.style.inset = '0';
      overlay.style.background = 'rgba(0,0,0,0.55)';
      overlay.style.display = 'grid';
      overlay.style.placeItems = 'center';
      overlay.style.zIndex = '9999';

      const starts = new Date(sourceSession.starts_at);
      const defaultTime = `${pad2(starts.getHours())}:${pad2(starts.getMinutes())}`;

      overlay.innerHTML = `
        <div style="width:min(560px, calc(100vw - 28px)); background:var(--bg3); border:1px solid var(--border); border-radius:14px; padding:16px; box-shadow: 0 18px 50px rgba(0,0,0,0.35);">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:12px;">
            <div>
              <h4 style="margin:0; font-size:14px;">Publicar en otro día</h4>
              <div style="margin-top:4px; font-size:12px; color:var(--text-muted);">
                Se crea una nueva serie semanal independiente.
              </div>
            </div>
            <button type="button" id="duplicate-close" style="padding:8px 10px; background:transparent; border:1px solid var(--border); border-radius:10px; color:var(--text); cursor:pointer;">Cerrar</button>
          </div>

          <div style="margin-top:12px; padding:10px 12px; background:var(--card); border:1px solid var(--border); border-radius:12px;">
            <div style="font-size:13px; font-weight:800;">${escapeHtml(sourceSession.class_type)}</div>
            <div style="margin-top:3px; font-size:12px; color:var(--text-muted);">${escapeHtml(sourceSession.instructor)} · ${escapeHtml(sourceSession.room)} · ${escapeHtml(sourceSession.capacity)} cupos</div>
          </div>

          <div style="margin-top:12px; display:grid; gap:10px;">
            <div style="display:grid; grid-template-columns: 1fr 1fr; gap:10px;">
              <div style="display:grid; gap:6px;">
                <label style="font-size:12px; color:var(--text-muted);">Día</label>
                <select id="duplicate-weekday" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:10px; color:var(--text);">
                  ${weekdayOptions.map((opt) => `<option value="${opt.value}">${opt.label}</option>`).join('')}
                </select>
              </div>
              <div style="display:grid; gap:6px;">
                <label style="font-size:12px; color:var(--text-muted);">Hora</label>
                <input id="duplicate-time" type="time" value="${defaultTime}" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:10px; color:var(--text);">
              </div>
            </div>
            <div style="display:grid; gap:6px;">
              <label style="font-size:12px; color:var(--text-muted);">Sala (opcional)</label>
              <input id="duplicate-room" type="text" value="${escapeHtml(sourceSession.room)}" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:10px; color:var(--text);">
            </div>

            <div id="duplicate-message" style="font-size:12px; color:var(--text-muted);"></div>
          </div>

          <div style="margin-top:12px; display:flex; justify-content:flex-end; gap:8px;">
            <button type="button" id="duplicate-cancel" style="padding:10px 14px; background:transparent; border:1px solid var(--border); border-radius:10px; color:var(--text); cursor:pointer;">Cancelar</button>
            <button type="button" id="duplicate-confirm" style="padding:10px 14px; background:var(--teal); border:none; border-radius:10px; color:#fff; cursor:pointer;">Crear repetición</button>
          </div>
        </div>
      `;

      const close = () => overlay.remove();
      overlay.addEventListener('click', (event) => {
        if (event.target === overlay) {
          close();
        }
      });

      overlay.querySelector('#duplicate-close')?.addEventListener('click', close);
      overlay.querySelector('#duplicate-cancel')?.addEventListener('click', close);

      overlay.querySelector('#duplicate-confirm')?.addEventListener('click', async () => {
        const messageBox = overlay.querySelector('#duplicate-message');
        const weekday = overlay.querySelector('#duplicate-weekday')?.value;
        const timeValue = overlay.querySelector('#duplicate-time')?.value;
        const roomValue = overlay.querySelector('#duplicate-room')?.value?.trim() || sourceSession.room;

        const startsAt = computeNextStartsAtForWeekday({ weekday, timeHHMM: timeValue });
        if (!startsAt) {
          if (messageBox) {
            messageBox.textContent = 'Día/hora inválidos.';
          }
          return;
        }

        if (messageBox) {
          messageBox.textContent = 'Creando repetición...';
        }

        const response = await apiCall('/v1/operations/class-sessions', {
          method: 'POST',
          body: JSON.stringify({
            class_type: sourceSession.class_type,
            instructor: sourceSession.instructor,
            starts_at: startsAt,
            room: roomValue,
            branch_id: sourceSession.branch_id,
            capacity: Number(sourceSession.capacity || 15),
            repeat_weekly: true,
            is_active: sourceSession.is_active !== false,
          }),
        });

        if (response?.success) {
          if (messageBox) {
            const createdCount = response?.series?.created_count ?? 0;
            messageBox.textContent = `Serie creada. Se publicaron ${createdCount} fechas en el horizonte.`;
          }
          await renderAndBindSchedules(container);
          close();
          return;
        }

        if (messageBox) {
          messageBox.textContent = response?.error || 'No se pudo crear la repetición.';
        }
      });

      document.body.appendChild(overlay);
    };

    const toDatetimeLocalValue = (isoValue) => {
      const date = new Date(isoValue);
      const pad = (n) => String(n).padStart(2, '0');
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
    };

    const resetEditingState = () => {
      editingSessionId = null;
      form?.reset();
      if (capacityInput) {
        capacityInput.value = '15';
      }
      if (startsInput) {
        startsInput.disabled = false;
      }
      if (repeatInput) {
        repeatInput.checked = false;
        repeatInput.disabled = false;
      }
      if (disabledInput) {
        disabledInput.checked = false;
      }
      if (saveButton) {
        saveButton.textContent = 'Guardar clase';
      }
      if (formTitle) {
        formTitle.textContent = 'Crear nueva clase';
      }
      if (cancelEditButton) {
        cancelEditButton.style.display = 'none';
      }
    };

    const applyEditingState = (sessionId) => {
      const session = sessionsById[Number(sessionId)];
      if (!session) {
        return;
      }

      editingSessionId = Number(session.id);
      if (classTypeInput) { classTypeInput.value = session.class_type || ''; }
      if (instructorInput) { instructorInput.value = session.instructor || ''; }
      if (startsInput) { startsInput.value = toDatetimeLocalValue(session.starts_at); }
      if (roomInput) { roomInput.value = session.room || ''; }
      if (branchInput) { branchInput.value = session.branch_id ? String(session.branch_id) : ''; }
      if (capacityInput) { capacityInput.value = String(session.capacity || 15); }

      const isSeries = Boolean(session.recurrence_id);
      if (startsInput) {
        // Editing a series changes all future occurrences; keep the anchor datetime stable.
        startsInput.disabled = isSeries;
      }
      if (repeatInput) {
        repeatInput.checked = false;
        repeatInput.disabled = true;
      }
      if (disabledInput) {
        disabledInput.checked = session.is_active === false;
      }

      if (saveButton) {
        saveButton.textContent = 'Guardar cambios';
      }
      if (formTitle) {
        formTitle.textContent = isSeries
          ? `Editar serie #${session.recurrence_id}`
          : `Editar clase #${session.id}`;
      }
      if (cancelEditButton) {
        cancelEditButton.style.display = 'inline-flex';
      }
      message.textContent = isSeries
        ? 'Editando serie recurrente: los cambios aplican a todas las fechas futuras.'
        : 'Editando clase seleccionada.';
    };

    document.querySelectorAll('.session-edit-btn').forEach((button) => {
      button.addEventListener('click', () => {
        applyEditingState(button.dataset.sessionId);
      });
    });

    document.querySelectorAll('.session-duplicate-btn').forEach((button) => {
      button.addEventListener('click', () => {
        const sessionId = Number(button.dataset.sessionId || 0);
        const session = sessionsById[sessionId];
        if (!sessionId || !session) {
          return;
        }
        openDuplicateOverlay(session);
      });
    });

    document.querySelectorAll('.session-delete-btn').forEach((button) => {
      button.addEventListener('click', async () => {
        const sessionId = Number(button.dataset.sessionId || 0);
        const session = sessionsById[sessionId];
        if (!sessionId || !session) {
          return;
        }

        const confirmed = window.confirm(session.recurrence_id
          ? `¿Detener la repetición de ${session.class_type} a partir de ${new Date(session.starts_at).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short', hour12: false })}? Se anulan los turnos desde esa fecha y se devuelven las clases.`
          : `¿Eliminar la clase ${session.class_type} (${new Date(session.starts_at).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short', hour12: false })})? Se anulan los turnos y se devuelven las clases.`);
        if (!confirmed) {
          return;
        }

        message.textContent = session.recurrence_id ? 'Deteniendo repetición...' : 'Eliminando clase...';
        const response = await apiCall(`/v1/operations/class-sessions/${sessionId}`, { method: 'DELETE' });

        if (response?.success) {
          const done = session.recurrence_id ? 'Repetición detenida.' : 'Clase eliminada.';
          await renderAndBindSchedules(container);
          // La lista se volvió a dibujar: el aviso va después, si no se pierde.
          if (response.affected?.length) {
            window.alert(`${done}\n\n${describeAffected(response)}`);
          }
          return;
        }

        message.textContent = response?.error || 'No se pudo eliminar la clase.';
      });
    });

    cancelEditButton?.addEventListener('click', () => {
      resetEditingState();
      message.textContent = 'Edición cancelada.';
    });

    form?.addEventListener('submit', async (event) => {
      event.preventDefault();
      message.textContent = 'Guardando clase...';

      const classType = classTypeInput?.value?.trim();
      const instructor = instructorInput?.value?.trim();
      const startsRaw = startsInput?.value;
      const room = roomInput?.value?.trim();
      const capacity = Number(capacityInput?.value || 0);

      if (!classType || !instructor || !startsRaw || !room || capacity <= 0) {
        message.textContent = 'Completá todos los campos correctamente.';
        return;
      }

      if (branchInput && !branchInput.value) {
        message.textContent = 'Elegí la sucursal.';
        return;
      }

      const normalizedStartsRaw = startsRaw.trim();
      const startsAt = normalizedStartsRaw.length === 16
        ? `${normalizedStartsRaw}:00`
        : normalizedStartsRaw;

      if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(startsAt)) {
        message.textContent = 'Fecha/hora inválida. Usá formato YYYY-MM-DDTHH:MM.';
        return;
      }

      const endpoint = editingSessionId
        ? `/v1/operations/class-sessions/${editingSessionId}`
        : '/v1/operations/class-sessions';
      const method = editingSessionId ? 'PUT' : 'POST';

      const repeatWeekly = Boolean(repeatInput?.checked);
      const isDisabled = Boolean(disabledInput?.checked);

      const response = await apiCall(endpoint, {
        method,
        body: JSON.stringify({
          class_type: classType,
          instructor,
          starts_at: startsAt,
          room,
          ...(branchInput ? { branch_id: Number(branchInput.value) } : {}),
          capacity,
          repeat_weekly: !editingSessionId && repeatWeekly,
          is_active: !isDisabled,
        }),
      });

      if (response?.success) {
        message.textContent = editingSessionId
          ? 'Clase actualizada correctamente.'
          : 'Clase creada correctamente.';
        resetEditingState();
        await renderAndBindSchedules(container);
        return;
      }

      message.textContent = response?.error || 'No se pudo crear la clase.';
    });

    refreshButton?.addEventListener('click', async () => {
      await renderAndBindSchedules(container);
    });

    resetEditingState();
  }

  async function loadAdminDashboard() {
    const data = await apiCall("/admin/dashboard");
    const container = document.getElementById("admin-dashboard");
    if (data?.stats) {
      container.innerHTML = `
        <div class="stats-grid">
          <button type="button" class="stat-card stat-card-link" data-page="admin-invoices">
            <div class="stat-icon">💰</div>
            <div class="stat-value">$${(data.stats.billing_total || data.stats.total_revenue || 0).toLocaleString()}</div>
            <div class="stat-label">Facturación Total</div>
          </button>
          <button type="button" class="stat-card stat-card-link" data-page="admin-schedules">
            <div class="stat-icon">📅</div>
            <div class="stat-value">${data.stats.total_bookings || 0}</div>
            <div class="stat-label">Turnos Totales</div>
          </button>
          <button type="button" class="stat-card stat-card-link" data-page="admin-schedules">
            <div class="stat-icon">⚠️</div>
            <div class="stat-value">${data.stats.cancelled_bookings_30d || 0}</div>
            <div class="stat-label">Turnos cancelados (30 días)</div>
          </button>
          <button type="button" class="stat-card stat-card-link" data-page="admin-schedules">
            <div class="stat-icon">🏋️</div>
            <div class="stat-value">${data.stats.total_classes || 0}</div>
            <div class="stat-label">Clases Totales</div>
          </button>
          <button type="button" class="stat-card stat-card-link" data-page="admin-users">
            <div class="stat-icon">👥</div>
            <div class="stat-value">${data.stats.total_users || 0}</div>
            <div class="stat-label">Clientes Totales</div>
          </button>
          <button type="button" class="stat-card stat-card-link" data-page="admin-users">
            <div class="stat-icon">✓</div>
            <div class="stat-value">${data.stats.active_users || 0}</div>
            <div class="stat-label">Membresías Activas</div>
          </button>
        </div>
        <div style="margin-top:24px;">
          <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:16px;">
            <h3 style="font-size:16px;">Últimos clientes registrados</h3>
            <button type="button" class="btn-sm" data-page="admin-users">Ver todos</button>
          </div>
          ${data.recent_users
            .map(
              (user) => `
            <div style="display:flex; justify-content:space-between; padding:12px; background:var(--bg3); border-radius:8px; margin-bottom:8px;">
              <div>
                <div style="font-weight:600;">${escapeHtml(user.name)}</div>
                <div style="font-size:12px; color:var(--text-muted);">${escapeHtml(user.email)}</div>
              </div>
              <span style="padding:4px 10px; background:${
                user.plan_status === "active" ? "rgba(78,205,196,0.15)" : "rgba(230,138,0,0.15)"
              }; color:${user.plan_status === "active" ? "var(--success)" : "var(--orange)"}; border-radius:20px; font-size:11px; font-weight:700;">
                ${escapeHtml(user.plan || "Sin plan")}
              </span>
            </div>
          `,
            )
            .join("")}
        </div>
      `;
      if (navigate) {
        container.querySelectorAll("[data-page]").forEach((element) => {
          element.addEventListener("click", () => navigate(element.dataset.page));
        });
      }
    } else {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar datos de administración</p>';
    }
  }

  async function loadAdminUsers() {
    const container = document.getElementById("admin-users");
    if (!container) {
      return;
    }

    const [usersData] = await Promise.all([apiCall("/admin/users"), loadBranchList()]);
    // Recepción no importa socios ni ajusta clases a mano: eso queda para el administrador.
    const staff = isStaffUser();

    if (!usersData?.users) {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar los clientes</p>';
      return;
    }

    const renderUsersRows = (users) =>
      users
        .map(
          (user) => `
            <tr style="border-bottom:1px solid var(--border);">
              <td style="padding:12px 8px; font-size:13px;">${escapeHtml(user.name)} ${escapeHtml(user.last_name || "")}</td>
              <td style="padding:12px 8px; font-size:13px; color:var(--text-muted);">${escapeHtml(user.email || "-")}${
                user.dni ? `<div style="font-size:11px;">DNI ${escapeHtml(user.dni)}</div>` : ""
              }</td>
              <td style="padding:12px 8px; font-size:13px;">${escapeHtml(user.gym_name || "-")}${
                branches.length && user.role === "cliente"
                  ? `<div style="font-size:11px; color:${user.branch_name ? "var(--text-muted)" : "var(--danger)"};">${escapeHtml(user.branch_name || "Sin sucursal")}</div>`
                  : ""
              }</td>
              <td style="padding:12px 8px; text-align:center;"><span style="padding:4px 10px; background:var(--bg3); border-radius:20px; font-size:11px;">${escapeHtml(user.plan || "Sin plan")}</span></td>
              <td style="padding:12px 8px; text-align:center;">
                <span style="padding:4px 10px; background:${
                  user.plan_status === "active" ? "rgba(78,205,196,0.15)" : "rgba(255,107,107,0.15)"
                }; color:${user.plan_status === "active" ? "var(--success)" : "var(--danger)"}; border-radius:20px; font-size:11px; font-weight:700;">
                  ${user.plan_status === "active" ? "Activo" : "Inactivo"}
                </span>
              </td>
              <td style="padding:12px 8px; text-align:center;">
                <span style="padding:4px 10px; background:${
                  user.role === "admin" ? "rgba(230,138,0,0.15)" : "rgba(26,95,102,0.15)"
                }; color:${user.role === "admin" ? "var(--orange)" : "var(--teal)"}; border-radius:20px; font-size:11px; font-weight:700;">
                  ${user.role === "admin" ? "Admin" : "Cliente"}
                </span>
              </td>
              <td style="padding:12px 8px; text-align:center; font-weight:700;">${escapeHtml(user.class_credits ?? 0)}</td>
              <td style="padding:12px 8px; text-align:center; font-size:12px; color:var(--text-muted);">${user.class_credits_from ? formatDate(user.class_credits_from) : "-"}</td>
              <td style="padding:12px 8px; text-align:center; font-size:12px; color:var(--text-muted);">${user.class_credits_until ? formatDate(user.class_credits_until) : "-"}</td>
              <td style="padding:12px 8px; text-align:right; white-space:nowrap;">
                ${user.role === "cliente" ? `<button type="button" class="user-profile-btn" data-user-id="${escapeHtml(user.id)}" style="padding:6px 10px; margin-right:6px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-size:12px;">Ficha</button>` : ""}
                ${staff ? "" : `<button type="button" class="user-edit-credits-btn" data-user-id="${escapeHtml(user.id)}" style="padding:6px 10px; margin-right:6px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;">Editar</button>
                <button type="button" class="user-add-credits-btn" data-user-id="${escapeHtml(user.id)}" style="padding:6px 10px; background:rgba(26,95,102,0.15); border:1px solid rgba(26,95,102,0.35); border-radius:8px; color:var(--teal); cursor:pointer; font-size:12px;">+ Clases</button>`}
              </td>
            </tr>
          `,
        )
        .join("");

    container.innerHTML = `
      <div id="admin-member-import"></div>
      <div style="padding:16px; background:var(--bg3); border-radius:12px; border:1px solid var(--border); margin-bottom:20px;">
        <h4 style="font-size:14px; margin-bottom:12px;">Crear cliente</h4>
        <form id="admin-create-client-form" style="display:grid; gap:10px;">
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <input id="new-client-name" type="text" placeholder="Nombre" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <input id="new-client-last-name" type="text" placeholder="Apellido" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          </div>
          <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:10px; align-items:end;">
            <input id="new-client-phone" type="tel" placeholder="Celular" aria-label="Celular" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <input id="new-client-dni" type="text" inputmode="numeric" placeholder="DNI" aria-label="DNI" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <label style="font-size:12px; color:var(--text-muted); display:grid; gap:4px;">Fecha de nacimiento
              <input id="new-client-birth" type="date" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            </label>
            ${branches.length ? `<select id="new-client-branch" aria-label="Sucursal" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);"><option value="">Seleccionar sucursal</option>${branchOptions()}</select>` : ""}
          </div>
          <div style="font-size:12px; color:var(--text-muted);">Para que pueda entrar a la app, cargá una contraseña: entra con su DNI (o su email). También podés hacerlo después desde la ficha.</div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <input id="new-client-email" type="email" placeholder="Email (opcional)" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <input id="new-client-password" type="password" autocomplete="new-password" placeholder="Contraseña (opcional, mín. 8)" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          </div>
          <div id="admin-users-message" style="font-size:12px; color:var(--text-muted);"></div>
          <div style="display:flex; justify-content:flex-end;">
            <button type="submit" style="padding:10px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer;">Crear cliente</button>
          </div>
        </form>
      </div>

      ${branches.length ? `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; gap:10px;">
        <label for="admin-users-branch-filter" style="font-size:12px; color:var(--text-muted);">Filtrar clientes por sucursal</label>
        <select id="admin-users-branch-filter" style="min-width:220px; padding:8px 10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          <option value="">Todas las sucursales</option>
          ${branchOptions()}
          <option value="none">Sin sucursal</option>
        </select>
      </div>` : ""}

      <table style="width:100%; border-collapse:collapse;">
        <thead>
          <tr style="border-bottom:1px solid var(--border);">
            <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Nombre</th>
            <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Email</th>
            <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Gimnasio</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Plan</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Rol</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Clases disponibles</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Desde</th>
            <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Hasta</th>
            <th style="text-align:right; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Acciones</th>
          </tr>
        </thead>
        <tbody id="admin-users-table-body">
          ${renderUsersRows(usersData.users)}
        </tbody>
      </table>

      <div id="admin-add-credits-modal" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.45); z-index:1200; align-items:center; justify-content:center; padding:20px;">
        <div style="width:100%; max-width:420px; background:var(--card); border:1px solid var(--border); border-radius:14px; box-shadow:0 16px 40px rgba(0,0,0,0.28); overflow:hidden;">
          <div style="display:flex; align-items:center; justify-content:space-between; padding:14px 16px; border-bottom:1px solid var(--border);">
            <h4 style="font-size:14px; margin:0;">Agregar clases manualmente</h4>
            <button type="button" id="admin-add-credits-close" style="border:none; background:transparent; color:var(--text-muted); font-size:20px; cursor:pointer; line-height:1;">×</button>
          </div>
          <form id="admin-add-credits-form" style="padding:16px; display:grid; gap:10px;">
            <div style="font-size:12px; color:var(--text-muted);" id="admin-add-credits-user"></div>
            <div>
              <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Cantidad de clases</label>
              <input id="admin-add-credits-quantity" type="number" min="1" step="1" value="1" style="width:100%; padding:10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            </div>
            <div>
              <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Fecha de vencimiento</label>
              <input id="admin-add-credits-until" type="date" style="width:100%; padding:10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            </div>
            <div id="admin-add-credits-message" style="font-size:12px; color:var(--text-muted); min-height:16px;"></div>
            <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:4px;">
              <button type="button" id="admin-add-credits-cancel" style="padding:9px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Cancelar</button>
              <button type="submit" style="padding:9px 12px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer;">Agregar clases</button>
            </div>
          </form>
        </div>
      </div>
    `;

    const { openMemberProfile } = createMemberProfileHandlers({
      apiCall,
      onSaved: () => loadAdminUsers(),
    });

    if (!staff) {
      mountMemberImport(document.getElementById("admin-member-import"), {
        apiCall,
        onImported: () => loadAdminUsers(),
      });
    }

    const form = document.getElementById("admin-create-client-form");
    const message = document.getElementById("admin-users-message");
    const filterSelect = document.getElementById("admin-users-branch-filter");
    const tableBody = document.getElementById("admin-users-table-body");
    const addCreditsModal = document.getElementById('admin-add-credits-modal');
    const addCreditsForm = document.getElementById('admin-add-credits-form');
    const addCreditsClose = document.getElementById('admin-add-credits-close');
    const addCreditsCancel = document.getElementById('admin-add-credits-cancel');
    const addCreditsUser = document.getElementById('admin-add-credits-user');
    const addCreditsQuantity = document.getElementById('admin-add-credits-quantity');
    const addCreditsUntil = document.getElementById('admin-add-credits-until');
    const addCreditsMessage = document.getElementById('admin-add-credits-message');

    const closeAddCreditsModal = () => {
      if (addCreditsModal) {
        addCreditsModal.style.display = 'none';
      }
      if (addCreditsForm) {
        addCreditsForm.dataset.userId = '';
      }
      if (addCreditsMessage) {
        addCreditsMessage.textContent = '';
      }
    };

    const openAddCreditsModal = (selectedUser) => {
      if (!addCreditsModal || !addCreditsForm) {
        return;
      }

      addCreditsForm.dataset.userId = String(selectedUser.id);
      if (addCreditsUser) {
        addCreditsUser.textContent = `Cliente: ${selectedUser.name} ${selectedUser.last_name || ''} (${selectedUser.email})`;
      }
      if (addCreditsQuantity) {
        addCreditsQuantity.value = '1';
      }
      if (addCreditsUntil) {
        addCreditsUntil.value = selectedUser.class_credits_until || '';
      }
      if (addCreditsMessage) {
        addCreditsMessage.textContent = '';
      }

      addCreditsModal.style.display = 'flex';
    };

    addCreditsClose?.addEventListener('click', closeAddCreditsModal);
    addCreditsCancel?.addEventListener('click', closeAddCreditsModal);
    addCreditsModal?.addEventListener('click', (event) => {
      if (event.target === addCreditsModal) {
        closeAddCreditsModal();
      }
    });

    addCreditsForm?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const selectedUserId = Number(addCreditsForm.dataset.userId || 0);
      if (!selectedUserId) {
        return;
      }

      const quantity = Number(addCreditsQuantity?.value || 0);
      const until = (addCreditsUntil?.value || '').trim();

      if (!quantity || quantity <= 0 || !until) {
        if (addCreditsMessage) {
          addCreditsMessage.textContent = 'Ingresá cantidad válida y fecha de vencimiento.';
        }
        return;
      }

      if (addCreditsMessage) {
        addCreditsMessage.textContent = 'Agregando clases...';
      }

      const response = await apiCall(`/v1/admin/users/${selectedUserId}/class-credits/add`, {
        method: 'POST',
        body: JSON.stringify({
          quantity,
          class_credits_until: until,
        }),
      });

      if (response?.success) {
        message.textContent = 'Clases agregadas correctamente.';
        closeAddCreditsModal();
        await loadAdminUsers();
        return;
      }

      if (addCreditsMessage) {
        addCreditsMessage.textContent = response?.error || 'No se pudieron agregar clases.';
      }
    });

    filterSelect?.addEventListener("change", () => {
      userBranchFilter = filterSelect.value;
      const filteredUsers = userBranchFilter
        ? usersData.users.filter((user) => user.role === "cliente" && String(user.branch_id || "none") === userBranchFilter)
        : usersData.users;

        if (!filteredUsers.length) {
          tableBody.innerHTML =
          '<tr><td colspan="10" style="padding:16px; text-align:center; color:var(--text-muted);">No hay clientes en la sucursal seleccionada.</td></tr>';
        return;
      }

      tableBody.innerHTML = renderUsersRows(filteredUsers);
    });
    if (filterSelect && userBranchFilter) {
      filterSelect.value = userBranchFilter;
      filterSelect.dispatchEvent(new Event("change"));
    }

    tableBody?.addEventListener('click', async (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) {
        return;
      }

      const profileButton = target.closest('.user-profile-btn');
      if (profileButton) {
        openMemberProfile(Number(profileButton.dataset.userId));
        return;
      }

      const editButton = target.closest('.user-edit-credits-btn');
      const addButton = target.closest('.user-add-credits-btn');
      const selectedUserId = Number((editButton || addButton)?.dataset.userId || 0);
      if (!selectedUserId) {
        return;
      }

      const selectedUser = usersData.users.find((user) => Number(user.id) === selectedUserId);
      if (!selectedUser) {
        return;
      }

      if (editButton) {
        const classCreditsInput = window.prompt(`Clases disponibles para ${selectedUser.name}:`, String(selectedUser.class_credits ?? 0));
        if (classCreditsInput === null) {
          return;
        }

        const fromInput = window.prompt('Fecha Desde (YYYY-MM-DD, vacío para quitar):', selectedUser.class_credits_from || '');
        if (fromInput === null) {
          return;
        }

        const untilInput = window.prompt('Fecha Hasta (YYYY-MM-DD, vacío para quitar):', selectedUser.class_credits_until || '');
        if (untilInput === null) {
          return;
        }

        const response = await apiCall(`/v1/admin/users/${selectedUserId}/class-credits`, {
          method: 'PATCH',
          body: JSON.stringify({
            class_credits: Number(classCreditsInput || 0),
            class_credits_from: fromInput.trim() || null,
            class_credits_until: untilInput.trim() || null,
          }),
        });

        if (response?.success) {
          message.textContent = 'Saldo de clases actualizado.';
          await loadAdminUsers();
          return;
        }

        message.textContent = response?.error || 'No se pudo actualizar el saldo de clases.';
        return;
      }

      if (addButton) {
        openAddCreditsModal(selectedUser);
      }
    });

    form?.addEventListener("submit", async (event) => {
      event.preventDefault();
      message.textContent = "Creando cliente...";

      const payload = {
        name: document.getElementById("new-client-name")?.value?.trim(),
        last_name: document.getElementById("new-client-last-name")?.value?.trim(),
        email: document.getElementById("new-client-email")?.value?.trim(),
        password: document.getElementById("new-client-password")?.value || "",
        phone: document.getElementById("new-client-phone")?.value?.trim(),
        dni: document.getElementById("new-client-dni")?.value?.trim(),
        birth_date: document.getElementById("new-client-birth")?.value || "",
        branch_id: document.getElementById("new-client-branch")?.value || null,
      };

      if (!payload.name) {
        message.textContent = "Completá el nombre.";
        return;
      }

      const response = await apiCall("/v1/admin/users", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      if (response?.success) {
        message.textContent = "Cliente creado correctamente.";
        await loadAdminUsers();
        return;
      }

      message.textContent = response?.error || "No se pudo crear el cliente.";
    });
  }

  async function loadAdminInvoices() {
    const data = await apiCall("/admin/invoices");
    const container = document.getElementById("admin-invoices");
    if (data?.invoices) {
      container.innerHTML = `
        <table style="width:100%; border-collapse:collapse;">
          <thead>
            <tr style="border-bottom:1px solid var(--border);">
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Factura</th>
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Fecha</th>
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Descripción</th>
              <th style="text-align:right; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Monto</th>
              <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
            </tr>
          </thead>
          <tbody>
            ${data.invoices
              .map(
                (invoice) => `
              <tr style="border-bottom:1px solid var(--border);">
                <td style="padding:12px 8px; font-size:13px;">${escapeHtml(invoice.invoice_number || `#${invoice.id}`)}</td>
                <td style="padding:12px 8px; font-size:13px;">${invoice.date ? formatDate(invoice.date) : "-"}</td>
                <td style="padding:12px 8px; font-size:13px;">${escapeHtml(invoice.description || "-")}</td>
                <td style="padding:12px 8px; font-size:13px; text-align:right; color:var(--orange-light); font-weight:600;">$${(invoice.amount || 0).toLocaleString()}</td>
                <td style="padding:12px 8px; text-align:center;">
                  <span style="padding:4px 10px; background:${
                    invoice.status === "paid" ? "rgba(78,205,196,0.15)" : "rgba(230,138,0,0.15)"
                  }; color:${invoice.status === "paid" ? "var(--success)" : "var(--orange)"}; border-radius:20px; font-size:11px; font-weight:700;">
                    ${invoice.status === "paid" ? "Pagado" : "Pendiente"}
                  </span>
                </td>
              </tr>
            `,
              )
              .join("")}
          </tbody>
        </table>
      `;
    } else {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar facturas</p>';
    }
  }

  async function loadAdminSchedules() {
    const container = document.getElementById("admin-schedules");
    if (!container) {
      return;
    }

    container.innerHTML = '<div class="loading">Cargando agenda...</div>';
    await renderAndBindSchedules(container);
  }

  return {
    loadAdminDashboard,
    loadAdminUsers,
    loadAdminInvoices,
    loadAdminSchedules,
  };
}
