import { canAccessPage } from '../core/auth/authorization.js';
import { MENU_ENTRIES } from './menu-definition.js';

/** @typedef {import('../core/contracts/types.js').UserRole} UserRole */

/**
 * @param {UserRole} role
 */
export function buildMenu(role) {
  const container = document.getElementById('menu-container');
  let menuHTML = '';

  MENU_ENTRIES.forEach((entry) => {
    const roles = entry.roles || ['cliente', 'admin'];
    if (!roles.includes(role)) {
      return;
    }

    if (entry.type === 'section') {
      menuHTML += `<div class="nav-section">${entry.label}</div>`;
      return;
    }

    if (!entry.page || !canAccessPage(role, entry.page)) {
      return;
    }

    const activeClass = entry.page === 'dashboard' ? ' active' : '';
    const badge = entry.badge
      ? `<span class="badge"${entry.badgeId ? ` id="${entry.badgeId}"` : ''}>${entry.badge}</span>`
      : '';

    menuHTML += `<a class="nav-item${activeClass}" onclick="showPage('${entry.page}', this)"><span class="icon">${entry.icon || ''}</span> ${entry.label} ${badge}</a>`;
  });

  if (!menuHTML) {
    menuHTML = '<div class="nav-section">Sin accesos</div>';
  }

  container.innerHTML = menuHTML;
}
