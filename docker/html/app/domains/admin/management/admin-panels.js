export function createAdminPanelsHandlers({ apiCall, formatDate }) {
  async function fetchUpcomingSessions() {
    const data = await apiCall('/v1/operations/class-sessions');
    return data?.sessions || [];
  }

  function renderSessionsTable(sessions) {
    if (!sessions.length) {
      return '<p style="color:var(--text-muted); margin-top:12px;">No hay clases creadas todavía.</p>';
    }

    return `
      <table style="width:100%; border-collapse:collapse; margin-top:12px;">
        <thead>
          <tr style="border-bottom:1px solid var(--border);">
            <th style="text-align:left; padding:10px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Clase</th>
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
            <tr style="border-bottom:1px solid var(--border);">
              <td style="padding:10px 8px; font-size:13px;">${session.class_type}</td>
              <td style="padding:10px 8px; font-size:13px; color:var(--text-muted);">${new Date(session.starts_at).toLocaleString('es-AR')}</td>
              <td style="padding:10px 8px; font-size:13px;">${session.instructor}</td>
              <td style="padding:10px 8px; font-size:13px;">${session.room}</td>
              <td style="padding:10px 8px; text-align:center; font-size:13px;">
                <span style="padding:4px 10px; background:rgba(78,205,196,0.15); color:var(--success); border-radius:20px; font-size:11px; font-weight:700;">
                  ${session.spots_available}/${session.capacity}
                </span>
              </td>
              <td style="padding:10px 8px; text-align:center; font-size:13px;">${session.waitlist_count}</td>
              <td style="padding:10px 8px; text-align:right; font-size:13px;">
                <button type="button" class="session-edit-btn" data-session-id="${session.id}" style="padding:6px 10px; margin-right:6px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Editar</button>
                <button type="button" class="session-delete-btn" data-session-id="${session.id}" style="padding:6px 10px; background:rgba(255,107,107,0.12); border:1px solid rgba(255,107,107,0.35); border-radius:8px; color:var(--danger); cursor:pointer;">Eliminar</button>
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
          ${renderSessionsTable(sessions)}
        </div>
      </div>
    `;
  }

  async function renderAndBindSchedules(container) {
    const sessions = await fetchUpcomingSessions();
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
      if (capacityInput) { capacityInput.value = String(session.capacity || 15); }

      if (saveButton) {
        saveButton.textContent = 'Guardar cambios';
      }
      if (formTitle) {
        formTitle.textContent = `Editar clase #${session.id}`;
      }
      if (cancelEditButton) {
        cancelEditButton.style.display = 'inline-flex';
      }
      message.textContent = 'Editando clase seleccionada.';
    };

    document.querySelectorAll('.session-edit-btn').forEach((button) => {
      button.addEventListener('click', () => {
        applyEditingState(button.dataset.sessionId);
      });
    });

    document.querySelectorAll('.session-delete-btn').forEach((button) => {
      button.addEventListener('click', async () => {
        const sessionId = Number(button.dataset.sessionId || 0);
        const session = sessionsById[sessionId];
        if (!sessionId || !session) {
          return;
        }

        const confirmed = window.confirm(`¿Eliminar la clase ${session.class_type} (${new Date(session.starts_at).toLocaleString('es-AR')})?`);
        if (!confirmed) {
          return;
        }

        message.textContent = 'Eliminando clase...';
        const response = await apiCall(`/v1/operations/class-sessions/${sessionId}`, { method: 'DELETE' });

        if (response?.success) {
          message.textContent = 'Clase eliminada correctamente.';
          await renderAndBindSchedules(container);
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

      const response = await apiCall(endpoint, {
        method,
        body: JSON.stringify({
          class_type: classType,
          instructor,
          starts_at: startsAt,
          room,
          capacity,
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
          <div class="stat-card">
            <div class="stat-icon">💰</div>
            <div class="stat-value">$${(data.stats.billing_total || data.stats.total_revenue || 0).toLocaleString()}</div>
            <div class="stat-label">Facturación Total</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">📅</div>
            <div class="stat-value">${data.stats.total_bookings || 0}</div>
            <div class="stat-label">Turnos Totales</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">⚠️</div>
            <div class="stat-value">${data.stats.cancelled_bookings_30d || 0}</div>
            <div class="stat-label">Turnos cancelados (30 días)</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">🏋️</div>
            <div class="stat-value">${data.stats.total_classes || 0}</div>
            <div class="stat-label">Clases Totales</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">👥</div>
            <div class="stat-value">${data.stats.total_users || 0}</div>
            <div class="stat-label">Clientes Totales</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">✓</div>
            <div class="stat-value">${data.stats.active_users || 0}</div>
            <div class="stat-label">Membresías Activas</div>
          </div>
        </div>
        <div style="margin-top:24px;">
          <h3 style="font-size:16px; margin-bottom:16px;">Últimos clientes registrados</h3>
          ${data.recent_users
            .map(
              (user) => `
            <div style="display:flex; justify-content:space-between; padding:12px; background:var(--bg3); border-radius:8px; margin-bottom:8px;">
              <div>
                <div style="font-weight:600;">${user.name}</div>
                <div style="font-size:12px; color:var(--text-muted);">${user.email}</div>
              </div>
              <span style="padding:4px 10px; background:${
                user.plan_status === "active" ? "rgba(78,205,196,0.15)" : "rgba(230,138,0,0.15)"
              }; color:${user.plan_status === "active" ? "var(--success)" : "var(--orange)"}; border-radius:20px; font-size:11px; font-weight:700;">
                ${user.plan || "Sin plan"}
              </span>
            </div>
          `,
            )
            .join("")}
        </div>
      `;
    } else {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar datos de administración</p>';
    }
  }

  async function loadAdminUsers() {
    const container = document.getElementById("admin-users");
    if (!container) {
      return;
    }

    const [usersData, gymsData] = await Promise.all([apiCall("/admin/users"), apiCall("/v1/admin/gyms")]);

    if (!usersData?.users || !gymsData?.gyms) {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar usuarios/gimnasios</p>';
      return;
    }

    const gymOptions = gymsData.gyms
      .map(
        (gym) => `<option value="${gym.id}">${gym.gym_name || "Mi Gimnasio"}${
          gym.gym_subdomain ? ` (${gym.gym_subdomain})` : ""
        }</option>`,
      )
      .join("");

    const renderUsersRows = (users) =>
      users
        .map(
          (user) => `
            <tr style="border-bottom:1px solid var(--border);">
              <td style="padding:12px 8px; font-size:13px;">${user.name} ${user.last_name || ""}</td>
              <td style="padding:12px 8px; font-size:13px; color:var(--text-muted);">${user.email}</td>
              <td style="padding:12px 8px; font-size:13px;">${user.gym_name || "-"}</td>
              <td style="padding:12px 8px; text-align:center;"><span style="padding:4px 10px; background:var(--bg3); border-radius:20px; font-size:11px;">${user.plan || "Sin plan"}</span></td>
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
              <td style="padding:12px 8px; text-align:center; font-weight:700;">${user.class_credits ?? 0}</td>
              <td style="padding:12px 8px; text-align:center; font-size:12px; color:var(--text-muted);">${user.class_credits_from ? formatDate(user.class_credits_from) : "-"}</td>
              <td style="padding:12px 8px; text-align:center; font-size:12px; color:var(--text-muted);">${user.class_credits_until ? formatDate(user.class_credits_until) : "-"}</td>
              <td style="padding:12px 8px; text-align:right; white-space:nowrap;">
                <button type="button" class="user-edit-credits-btn" data-user-id="${user.id}" style="padding:6px 10px; margin-right:6px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;">Editar</button>
                <button type="button" class="user-add-credits-btn" data-user-id="${user.id}" style="padding:6px 10px; background:rgba(26,95,102,0.15); border:1px solid rgba(26,95,102,0.35); border-radius:8px; color:var(--teal); cursor:pointer; font-size:12px;">+ Clases</button>
              </td>
            </tr>
          `,
        )
        .join("");

    container.innerHTML = `
      <div style="padding:16px; background:var(--bg3); border-radius:12px; border:1px solid var(--border); margin-bottom:20px;">
        <h4 style="font-size:14px; margin-bottom:12px;">Crear cliente y vincular gimnasio</h4>
        <form id="admin-create-client-form" style="display:grid; gap:10px;">
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <input id="new-client-name" type="text" placeholder="Nombre" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <input id="new-client-last-name" type="text" placeholder="Apellido" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <input id="new-client-email" type="email" placeholder="Email" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
            <input id="new-client-password" type="password" placeholder="Contraseña" style="padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Gimnasio</label>
            <select id="new-client-gym" style="width:100%; padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
              <option value="">Seleccionar gimnasio</option>
              ${gymOptions}
            </select>
          </div>
          <div id="admin-users-message" style="font-size:12px; color:var(--text-muted);"></div>
          <div style="display:flex; justify-content:flex-end;">
            <button type="submit" style="padding:10px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer;">Crear cliente</button>
          </div>
        </form>
      </div>

      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; gap:10px;">
        <div style="font-size:12px; color:var(--text-muted);">Filtrar clientes por gimnasio</div>
        <select id="admin-users-gym-filter" style="min-width:280px; padding:8px 10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text);">
          <option value="">Todos los gimnasios</option>
          ${gymOptions}
        </select>
      </div>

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

    const form = document.getElementById("admin-create-client-form");
    const message = document.getElementById("admin-users-message");
    const filterSelect = document.getElementById("admin-users-gym-filter");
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
      const selectedGymId = Number(filterSelect.value || 0);
      const filteredUsers = selectedGymId
        ? usersData.users.filter((user) => Number(user.gym_settings_id || 0) === selectedGymId)
        : usersData.users;

        if (!filteredUsers.length) {
          tableBody.innerHTML =
          '<tr><td colspan="10" style="padding:16px; text-align:center; color:var(--text-muted);">No hay clientes para el gimnasio seleccionado.</td></tr>';
        return;
      }

      tableBody.innerHTML = renderUsersRows(filteredUsers);
    });

    tableBody?.addEventListener('click', async (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement)) {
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
        gym_settings_id: Number(document.getElementById("new-client-gym")?.value || 0),
      };

      if (!payload.name || !payload.email || !payload.password || !payload.gym_settings_id) {
        message.textContent = "Completá nombre, email, contraseña y gimnasio.";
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
                <td style="padding:12px 8px; font-size:13px;">${invoice.invoice_number || `#${invoice.id}`}</td>
                <td style="padding:12px 8px; font-size:13px;">${invoice.date ? formatDate(invoice.date) : "-"}</td>
                <td style="padding:12px 8px; font-size:13px;">${invoice.description || "-"}</td>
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
