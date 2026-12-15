import { APP_EVENTS } from '../../../core/events/event-types.js';
import { setToken } from '../../../core/auth/session.js';

export function createProfileSectionHandlers({ apiCall, formatDate, eventBus, onProfileUpdated }) {
  async function loadPerfil() {
    const user = await apiCall('/auth/me');
    const container = document.getElementById('perfil-content');
    if (!user) {
      return;
    }

    container.innerHTML = `
      <form id="perfilForm" style="max-width:500px;">
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:16px;">
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Nombre</label>
            <input type="text" id="perfil-nombre" value="${user.name || ''}" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Apellido</label>
            <input type="text" id="perfil-apellido" value="${user.last_name || ''}" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
        </div>
        <div style="margin-top:16px;">
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Email</label>
          <input type="email" id="perfil-email" value="${user.email || ''}" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;" readonly>
        </div>
        <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:16px; margin-top:16px;">
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Peso (kg)</label>
            <input type="number" step="0.1" id="perfil-peso" value="${user.current_weight || ''}" placeholder="70.5" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Peso meta (kg)</label>
            <input type="number" step="0.1" id="perfil-peso-meta" value="${user.target_weight || ''}" placeholder="65" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Altura (m)</label>
            <input type="number" step="0.01" id="perfil-altura" value="${user.height || ''}" placeholder="1.75" style="width:100%; padding:12px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
        </div>
        <div id="perfil-mensaje" style="margin-top:16px; font-size:14px; text-align:center; display:none;"></div>
        <div style="margin-top:20px; display:flex; gap:12px;">
          <button type="submit" style="flex:1; padding:14px; background:linear-gradient(135deg, var(--teal), var(--orange)); border:none; border-radius:8px; color:#fff; font-size:15px; font-weight:600; cursor:pointer;">
            💾 Guardar Cambios
          </button>
        </div>
      </form>
      <div style="margin-top:24px; padding:16px; background:var(--bg3); border-radius:12px; max-width:500px;">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:600; margin-bottom:12px;">Información de cuenta</div>
        <div style="display:flex; justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">
          <span style="color:var(--text-muted);">Plan</span>
          <span style="font-weight:600;">${user.plan || 'No definido'}</span>
        </div>
        <div style="display:flex; justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">
          <span style="color:var(--text-muted);">Estado</span>
          <span style="font-weight:600; color:${user.plan_status === 'active' ? 'var(--success)' : 'var(--danger)'};">${user.plan_status === 'active' ? '✓ Activo' : '⏳ Inactivo'}</span>
        </div>
        <div style="display:flex; justify-content:space-between; padding:8px 0;">
          <span style="color:var(--text-muted);">Miembro desde</span>
          <span style="font-weight:600;">${user.membership_start ? formatDate(user.membership_start) : 'No definido'}</span>
        </div>
      </div>

      <div style="margin-top:24px; padding:16px; background:var(--bg3); border-radius:12px; max-width:500px;">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:600; margin-bottom:12px;">Cambiar contraseña</div>
        <form id="passwordForm" style="display:grid; gap:12px;">
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Contraseña actual</label>
            <input type="password" id="perfil-password-actual" placeholder="Ingresá tu contraseña actual" style="width:100%; padding:12px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Nueva contraseña</label>
            <input type="password" id="perfil-password-nueva" placeholder="Mínimo 8 caracteres" style="width:100%; padding:12px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div>
            <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Repetir nueva contraseña</label>
            <input type="password" id="perfil-password-confirmar" placeholder="Repetí la nueva contraseña" style="width:100%; padding:12px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
          </div>
          <div id="perfil-password-mensaje" style="font-size:13px; color:var(--text-muted);"></div>
          <button type="submit" style="padding:12px; background:linear-gradient(135deg, var(--teal), var(--orange)); border:none; border-radius:8px; color:#fff; font-size:14px; font-weight:600; cursor:pointer;">
            🔐 Actualizar contraseña
          </button>
        </form>
      </div>
    `;

    document.getElementById('perfilForm').addEventListener('submit', async (event) => {
      event.preventDefault();
      await guardarPerfil();
    });

    document.getElementById('passwordForm').addEventListener('submit', async (event) => {
      event.preventDefault();
      await cambiarPassword();
    });
  }

  async function guardarPerfil() {
    const mensaje = document.getElementById('perfil-mensaje');
    mensaje.style.display = 'block';
    mensaje.textContent = '⏳ Guardando...';
    mensaje.style.color = 'var(--text-muted)';

    const payload = {
      name: document.getElementById('perfil-nombre').value,
      last_name: document.getElementById('perfil-apellido').value,
      current_weight: parseFloat(document.getElementById('perfil-peso').value) || null,
      target_weight: parseFloat(document.getElementById('perfil-peso-meta').value) || null,
      height: parseFloat(document.getElementById('perfil-altura').value) || null,
    };

    const result = await apiCall('/profile', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });

    if (result?.success) {
      mensaje.textContent = '✓ Cambios guardados correctamente';
      mensaje.style.color = 'var(--success)';
      eventBus?.emit(APP_EVENTS.PROFILE_UPDATED, { source: 'profile-section' });
      if (typeof onProfileUpdated === 'function') {
        onProfileUpdated();
      }
      setTimeout(() => {
        mensaje.style.display = 'none';
      }, 3000);
    } else {
      mensaje.textContent = '✗ Error al guardar. Intenta de nuevo.';
      mensaje.style.color = 'var(--danger)';
    }
  }

  async function cambiarPassword() {
    const message = document.getElementById('perfil-password-mensaje');
    const currentPassword = document.getElementById('perfil-password-actual').value;
    const newPassword = document.getElementById('perfil-password-nueva').value;
    const confirmPassword = document.getElementById('perfil-password-confirmar').value;

    message.textContent = '⏳ Actualizando contraseña...';
    message.style.color = 'var(--text-muted)';

    const response = await apiCall('/profile/change-password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    });

    if (response?.success) {
      // Las otras sesiones se cierran; este dispositivo sigue con el token nuevo.
      if (response.token) setToken(response.token);
      message.textContent = response.message || '✓ Contraseña actualizada correctamente';
      message.style.color = 'var(--success)';
      document.getElementById('perfil-password-actual').value = '';
      document.getElementById('perfil-password-nueva').value = '';
      document.getElementById('perfil-password-confirmar').value = '';
      return;
    }

    message.textContent = response?.error || '✗ No se pudo actualizar la contraseña.';
    message.style.color = 'var(--danger)';
  }

  return { loadPerfil };
}
