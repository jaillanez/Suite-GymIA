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
          <h4 style="font-size:14px; margin-bottom:12px;">Crear nueva clase</h4>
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
              <button type="button" id="refresh-sessions" style="padding:10px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">Actualizar</button>
              <button type="submit" style="padding:10px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer;">Guardar clase</button>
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

    const form = document.getElementById('create-class-session-form');
    const message = document.getElementById('admin-schedules-message');
    const refreshButton = document.getElementById('refresh-sessions');

    form?.addEventListener('submit', async (event) => {
      event.preventDefault();
      message.textContent = 'Guardando clase...';

      const classType = document.getElementById('new-session-type')?.value?.trim();
      const instructor = document.getElementById('new-session-instructor')?.value?.trim();
      const startsRaw = document.getElementById('new-session-start')?.value;
      const room = document.getElementById('new-session-room')?.value?.trim();
      const capacity = Number(document.getElementById('new-session-capacity')?.value || 0);

      if (!classType || !instructor || !startsRaw || !room || capacity <= 0) {
        message.textContent = 'Completá todos los campos correctamente.';
        return;
      }

      const startsAt = new Date(startsRaw).toISOString();
      const response = await apiCall('/v1/operations/class-sessions', {
        method: 'POST',
        body: JSON.stringify({
          class_type: classType,
          instructor,
          starts_at: startsAt,
          room,
          capacity,
        }),
      });

      if (response?.success) {
        message.textContent = 'Clase creada correctamente.';
        await renderAndBindSchedules(container);
        return;
      }

      message.textContent = response?.error || 'No se pudo crear la clase.';
    });

    refreshButton?.addEventListener('click', async () => {
      await renderAndBindSchedules(container);
    });
  }

  async function loadAdminDashboard() {
    const data = await apiCall("/admin/dashboard");
    const container = document.getElementById("admin-dashboard");
    if (data?.stats) {
      container.innerHTML = `
        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-icon">👥</div>
            <div class="stat-value">${data.stats.total_users}</div>
            <div class="stat-label">Total Clientes</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">✓</div>
            <div class="stat-value">${data.stats.active_users}</div>
            <div class="stat-label">Membresías Activas</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">📋</div>
            <div class="stat-value">${data.stats.total_invoices}</div>
            <div class="stat-label">Total Facturas</div>
          </div>
          <div class="stat-card">
            <div class="stat-icon">💰</div>
            <div class="stat-value">$${(data.stats.total_revenue || 0).toLocaleString()}</div>
            <div class="stat-label">Ingresos Totales</div>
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
    const data = await apiCall("/admin/users");
    const container = document.getElementById("admin-users");
    if (data?.users) {
      container.innerHTML = `
        <table style="width:100%; border-collapse:collapse;">
          <thead>
            <tr style="border-bottom:1px solid var(--border);">
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Nombre</th>
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Email</th>
              <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Plan</th>
              <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
              <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Rol</th>
            </tr>
          </thead>
          <tbody>
            ${data.users
              .map(
                (user) => `
              <tr style="border-bottom:1px solid var(--border);">
                <td style="padding:12px 8px; font-size:13px;">${user.name} ${user.last_name || ""}</td>
                <td style="padding:12px 8px; font-size:13px; color:var(--text-muted);">${user.email}</td>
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
              </tr>
            `,
              )
              .join("")}
          </tbody>
        </table>
      `;
    } else {
      container.innerHTML = '<p style="color:var(--danger);">Error al cargar usuarios</p>';
    }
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
