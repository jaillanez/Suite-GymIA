import { APP_EVENTS } from '../../../core/events/event-types.js';
import { setCurrentUser } from '../../../core/auth/current-user.js';

/** @typedef {import('../../../core/contracts/types.js').UserRole} UserRole */
/** @typedef {import('../../../core/contracts/types.js').UserProfile} UserProfile */

export function createUserContextHandlers({ apiCall, buildMenu, clearSession, eventBus }) {
  /** @type {UserRole} */
  let currentUserRole = 'cliente';

  async function loadUserProfile() {
    /** @type {UserProfile | null} */
    const user = await apiCall('/auth/me');
    if (!user) {
      return;
    }

    currentUserRole = user.role || 'cliente';
    setCurrentUser(user);
    document.getElementById('user-name').textContent = user.name;
    document.getElementById('user-avatar').textContent = user.avatar_initials || user.name.substring(0, 2).toUpperCase();
    document.getElementById('user-plan').textContent =
      user.role === 'admin' ? '🛡️ Administrador'
        : user.role === 'recepcion' ? '🧾 Recepción'
          : user.plan_status === 'active' ? '⭐ Plan Activo' : '⏳ Sin plan';
    buildMenu(currentUserRole);
    eventBus?.emit(APP_EVENTS.USER_LOADED, { user, role: currentUserRole });
  }

  function logout() {
    clearSession();
    eventBus?.emit(APP_EVENTS.USER_LOGOUT, { role: currentUserRole });
    window.location.href = 'index.html';
  }

  function getCurrentUserRole() {
    return currentUserRole;
  }

  return {
    loadUserProfile,
    logout,
    getCurrentUserRole,
  };
}
