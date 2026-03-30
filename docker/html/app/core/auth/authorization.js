/** @typedef {import('../contracts/types.js').UserRole} UserRole */
/** @typedef {import('../contracts/types.js').AppPageId} AppPageId */

/** @type {Record<AppPageId, UserRole[]>} */
export const PAGE_ACCESS_RULES = {
  dashboard: ['cliente', 'admin'],
  gymia: ['cliente', 'admin'],
  rutinas: ['cliente', 'admin'],
  progreso: ['cliente', 'admin'],
  turnos: ['cliente', 'admin'],
  facturacion: ['cliente', 'admin'],
  acceso: ['cliente', 'admin'],
  perfil: ['cliente', 'admin'],
  'admin-dashboard': ['admin'],
  'admin-users': ['admin'],
  'admin-invoices': ['admin'],
  'admin-schedules': ['admin'],
  'admin-gym-config': ['admin'],
};

/**
 * @param {UserRole} role
 * @param {AppPageId} page
 */
export function canAccessPage(role, page) {
  const allowedRoles = PAGE_ACCESS_RULES[page] || [];
  return allowedRoles.includes(role);
}
