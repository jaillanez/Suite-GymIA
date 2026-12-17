import { canAccessPage } from '../core/auth/authorization.js';
import { MENU_ENTRIES, MOBILE_TABS } from './menu-definition.js';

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
  buildBottomNav(role);
}

/** Barra de abajo (solo se ve en pantallas chicas) con «Más» para abrir el menú completo. */
function buildBottomNav(role) {
  const nav = document.getElementById('bottom-nav');
  if (!nav) return;
  const tabs = (MOBILE_TABS[role] || []).filter((tab) => canAccessPage(role, tab.page));
  nav.innerHTML = tabs.map((tab) => `
    <button type="button" class="tab-item" data-page="${tab.page}"><span class="icon" aria-hidden="true">${tab.icon}</span>${tab.label}</button>`).join('')
    + '<button type="button" class="tab-item" data-action="more" aria-expanded="false" aria-controls="app-sidebar"><span class="icon" aria-hidden="true">☰</span>Más</button>';
  nav.querySelectorAll('[data-page]').forEach((button) => button.addEventListener('click', () => {
    const page = button.dataset.page;
    window.showPage?.(page, document.querySelector(`.nav-item[onclick*="showPage('${page}'"]`));
  }));
  nav.querySelector('[data-action="more"]').addEventListener('click', () => setDrawer(!document.body.classList.contains('nav-open')));
  document.getElementById('nav-backdrop')?.addEventListener('click', () => setDrawer(false));
}

export function setDrawer(open) {
  document.body.classList.toggle('nav-open', open);
  document.querySelector('#bottom-nav [data-action="more"]')?.setAttribute('aria-expanded', String(open));
}

/** Marca la pestaña de la sección abierta y cierra el menú deslizable. */
export function markActiveTab(page) {
  document.querySelectorAll('#bottom-nav [data-page]').forEach((tab) => {
    const active = tab.dataset.page === page;
    tab.classList.toggle('active', active);
    if (active) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current');
  });
  setDrawer(false);
}
