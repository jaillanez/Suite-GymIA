/** @typedef {import('../../../core/contracts/types.js').RoutineEntry} RoutineEntry */
/** @typedef {import('../../../core/contracts/types.js').ScheduleEntry} ScheduleEntry */
/** @typedef {import('../../../core/contracts/types.js').ProgressEntry} ProgressEntry */

export function createTrainingSectionHandlers({ apiCall, formatDate }) {
  async function loadDashboard() {
    const data = await apiCall('/dashboard');
    if (!data) return;

    const html = `
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-icon">⏱</div>
          <div class="stat-value">${data.today?.duration_minutes || 0}m</div>
          <div class="stat-label">Tiempo hoy en gym</div>
          <div class="stat-change up">↑ ${data.weekly?.workouts || 0} entrenamientos esta semana</div>
        </div>
        <div class="stat-card">
          <div class="stat-icon">🔥</div>
          <div class="stat-value">${data.today?.calories_burned || 0}</div>
          <div class="stat-label">Calorías hoy</div>
          <div class="stat-change up">↑ ${data.monthly?.workouts || 0} este mes</div>
        </div>
        <div class="stat-card">
          <div class="stat-icon">💪</div>
          <div class="stat-value">${data.monthly?.workouts || 0}</div>
          <div class="stat-label">Rutinas completadas</div>
          <div class="stat-change up">↑ Este mes</div>
        </div>
        <div class="stat-card">
          <div class="stat-icon">📈</div>
          <div class="stat-value">${data.user?.plan || 'Sin plan'}</div>
          <div class="stat-label">Plan actual</div>
          <div class="stat-change up">${data.user?.plan_status === 'active' ? '✓ Activo' : '⏳ Inactivo'}</div>
        </div>
      </div>
      <div class="main-grid">
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div class="card">
            <div class="card-header"><div class="card-title"><span class="icon">🏋️</span> Rutinas</div><button class="btn-sm" onclick="showPage('rutinas')">Ver todas</button></div>
            <div id="dashboard-rutinas"><div class="loading">Cargando...</div></div>
          </div>
          <div class="card">
            <div class="card-header"><div class="card-title"><span class="icon">📈</span> Progreso</div></div>
            <div class="progress-item"><div class="progress-label"><span>Entrenamientos</span><span>${data.weekly?.days_active || 0}/7 días</span></div><div class="progress-bar"><div class="progress-fill" style="width:${((data.weekly?.days_active || 0) / 7) * 100}%"></div></div></div>
          </div>
        </div>
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div class="card">
            <div class="card-header"><div class="card-title"><span class="icon">📅</span> Próximos Turnos</div></div>
            <div id="dashboard-turnos"><div class="loading">Cargando...</div></div>
          </div>
        </div>
      </div>
    `;

    document.getElementById('main-content').innerHTML = html;
    loadDashboardRutinas();
    loadDashboardTurnos();
  }

  async function loadDashboardRutinas() {
    const data = await apiCall('/routines');
    const container = document.getElementById('dashboard-rutinas');
    if (data?.routines?.length) {
      container.innerHTML = data.routines
        .slice(0, 3)
        .map(
          (routine) => `
          <div class="ejercicio-item">
            <div class="ej-check" onclick="this.classList.toggle('done'); this.textContent = this.classList.contains('done') ? '✓' : ''"></div>
            <div class="ej-info"><div class="ej-name">${routine.name}</div><div class="ej-detail">${routine.muscle_group || 'General'}</div></div>
          </div>
        `,
        )
        .join('');
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);">No hay rutinas disponibles</p>';
    }
  }

  async function loadDashboardTurnos() {
    const data = await apiCall('/schedules');
    const container = document.getElementById('dashboard-turnos');
    if (data?.schedules?.length) {
      container.innerHTML = data.schedules
        .slice(0, 3)
        .map(
          (schedule) => `
          <div class="turno-item">
            <div class="turno-dot spinning"></div>
            <div class="turno-info"><div class="turno-name">${schedule.class_type}</div><div class="turno-time">${new Date(schedule.date).toLocaleString('es-AR')}</div></div>
            <span class="turno-badge confirmed">${schedule.status}</span>
          </div>
        `,
        )
        .join('');
      document.getElementById('turnos-badge').textContent = data.schedules.length;
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);">No hay turnos reservados</p>';
    }
  }

  async function loadRutinas() {
    const data = await apiCall('/routines');
    const container = document.getElementById('rutinas-lista');
    if (data?.routines?.length) {
      container.innerHTML = data.routines
        .map(
          (routine) => `
          <div style="padding:16px; background:var(--bg3); border-radius:12px; margin-bottom:12px; border:1px solid var(--border);">
            <div style="font-weight:700; font-size:16px; margin-bottom:8px;">${routine.name}</div>
            <div style="color:var(--text-muted); font-size:13px;">${routine.muscle_group || 'General'}</div>
            ${routine.exercises?.length ? `<div style="margin-top:12px; font-size:12px; color:var(--text-muted);">${routine.exercises.length} ejercicios</div>` : ''}
          </div>
        `,
        )
        .join('');
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);">No hay rutinas disponibles</p>';
    }
  }

  async function loadTurnos() {
    const data = await apiCall('/schedules');
    const container = document.getElementById('turnos-lista');
    if (data?.schedules?.length) {
      container.innerHTML = data.schedules
        .map(
          (schedule) => `
          <div class="turno-item">
            <div class="turno-dot spinning"></div>
            <div class="turno-info">
              <div class="turno-name">${schedule.class_type}</div>
              <div class="turno-time">${new Date(schedule.date).toLocaleString('es-AR')} · ${schedule.instructor || ''} · ${schedule.room || ''}</div>
            </div>
            <span class="turno-badge confirmed">${schedule.status}</span>
          </div>
        `,
        )
        .join('');
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);">No hay turnos reservados</p>';
    }
  }

  async function loadProgreso() {
    const data = await apiCall('/progress');
    const container = document.getElementById('progreso-content');
    if (data?.progress?.length) {
      container.innerHTML = data.progress
        .map(
          (progress) => `
          <div style="padding:12px; background:var(--bg3); border-radius:8px; margin-bottom:8px; display:flex; justify-content:space-between;">
            <span>${formatDate(progress.date)}</span>
            <span style="color:var(--orange-light); font-weight:700;">${progress.weight ? `${progress.weight} kg` : '-'}</span>
          </div>
        `,
        )
        .join('');
    } else {
      container.innerHTML = '<p style="color:var(--text-muted);">No hay registro de progreso</p>';
    }
  }

  async function generarQR() {
    const data = await apiCall('/access/qr');
    if (data) {
      alert(`QR generado:\n${data.qr_data}`);
    }
  }

  return {
    loadDashboard,
    loadRutinas,
    loadTurnos,
    loadProgreso,
    generarQR,
  };
}
