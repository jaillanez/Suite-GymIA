/** @typedef {import('../contracts/types.js').UserRole} UserRole */
/** @typedef {import('../contracts/types.js').AppPageId} AppPageId */

/** @type {Record<AppPageId, UserRole[]>} */
export const PAGE_ACCESS_RULES = {
  dashboard: ['cliente'],
  gymia: ['cliente', 'admin'],
  rutinas: ['cliente'],
  progreso: ['cliente'],
  turnos: ['cliente'],
  facturacion: ['cliente'],
  acceso: ['cliente'],
  perfil: ['cliente'],
  'admin-dashboard': ['admin'],
  'admin-users': ['admin', 'recepcion'],
  'admin-bookings': ['admin', 'recepcion'],
  'admin-cash': ['admin', 'recepcion'],
  'admin-assistant': ['admin', 'recepcion'],
  'admin-reminders': ['admin', 'recepcion'],
  'admin-drift': ['admin', 'recepcion'],
  'admin-birthdays': ['admin', 'recepcion'],
  'admin-instructors': ['admin', 'recepcion'],
  'admin-staff': ['admin'],
  'admin-memberships': ['admin'],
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
