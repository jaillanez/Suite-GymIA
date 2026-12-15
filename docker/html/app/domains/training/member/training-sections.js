/** @typedef {import('../../../core/contracts/types.js').RoutineEntry} RoutineEntry */
/** @typedef {import('../../../core/contracts/types.js').ScheduleEntry} ScheduleEntry */
/** @typedef {import('../../../core/contracts/types.js').ProgressEntry} ProgressEntry */

import { cancelBookingQuestion } from '../../../core/bookings/cancel-question.js';
import { escapeHtml } from '../../../core/security/html.js';

export function createTrainingSectionHandlers({ apiCall, formatDate }) {
  function scheduleStatusMeta(status) {
    const normalized = String(status || '').toLowerCase();
    if (normalized === 'consumido') {
      return { label: 'Consumido', className: 'confirmed' };
    }
    if (normalized === 'waitlist') {
      return { label: 'Espera', className: 'pending' };
    }
    if (normalized === 'cancelled') {
      return { label: 'Cancelado', className: 'pending' };
    }
    return { label: 'Confirmado', className: 'confirmed' };
  }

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
    const upcomingSchedules = data?.upcoming_schedules || data?.schedules || [];
    if (upcomingSchedules.length) {
      container.innerHTML = upcomingSchedules
        .slice(0, 3)
        .map(
          (schedule) => `
          <div class="turno-item">
            <div class="turno-dot spinning"></div>
            <div class="turno-info"><div class="turno-name">${escapeHtml(schedule.class_type)}</div><div class="turno-time">${new Date(schedule.date).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short', hour12: false })}</div></div>
            <span class="turno-badge confirmed">${scheduleStatusMeta(schedule.status).label}</span>
          </div>
        `,
        )
        .join('');
      document.getElementById('turnos-badge').textContent = upcomingSchedules.length;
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
    const upcomingSchedules = data?.upcoming_schedules || data?.schedules || [];
    const historySchedules = data?.history_schedules || [];

    const renderSchedules = (schedules) =>
      schedules
        .map((schedule) => {
          const statusMeta = scheduleStatusMeta(schedule.status);
          return `
            <div class="turno-item">
              <div class="turno-dot spinning"></div>
              <div class="turno-info">
                <div class="turno-name">${escapeHtml(schedule.class_type)}</div>
                <div class="turno-time">${new Date(schedule.date).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short', hour12: false })} · ${escapeHtml(schedule.instructor || '')} · ${escapeHtml(schedule.room || '')}</div>
              </div>
              <span class="turno-badge ${statusMeta.className}">${statusMeta.label}</span>
              ${schedule.session_id && schedule.segment === 'upcoming'
                ? `<button type="button" data-cancel-session="${escapeHtml(schedule.session_id)}" style="margin-left:8px; padding:8px 12px; border:1px solid var(--border); border-radius:8px; background:transparent; color:var(--danger); font:inherit; font-size:12px; cursor:pointer;">Cancelar</button>`
                : ''}
            </div>
          `;
        })
        .join('');

    const upcomingBlock = upcomingSchedules.length
      ? renderSchedules(upcomingSchedules)
      : '<p style="color:var(--text-muted);">No hay turnos reservados</p>';

    const historyBlock = historySchedules.length
      ? renderSchedules(historySchedules)
      : '<p style="color:var(--text-muted);">No hay turnos consumidos o pasados en los últimos 180 días</p>';

    container.innerHTML = `
      <div style="padding:12px 14px; margin-bottom:10px; border:1px solid var(--border); border-radius:10px; background:var(--bg3);">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:700; letter-spacing:0.04em; margin-bottom:8px;">Próximos turnos</div>
        ${upcomingBlock}
      </div>
      <div style="padding:12px 14px; border:1px solid var(--border); border-radius:10px; background:var(--bg3);">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:700; letter-spacing:0.04em; margin-bottom:8px;">Historial (últimos 180 días)</div>
        ${historyBlock}
      </div>
    `;

    container.querySelectorAll('[data-cancel-session]').forEach((button) => {
      button.addEventListener('click', async () => {
        const schedule = upcomingSchedules.find((item) => String(item.session_id) === button.dataset.cancelSession);
        if (!confirm(cancelBookingQuestion(schedule))) return;
        button.disabled = true;
        const response = await apiCall(`/v1/operations/class-sessions/${encodeURIComponent(button.dataset.cancelSession)}/book`, { method: 'DELETE' });
        if (!response?.success) {
          button.disabled = false;
          alert(response?.error || 'No se pudo cancelar el turno.');
          return;
        }
        loadTurnos();
      });
    });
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
