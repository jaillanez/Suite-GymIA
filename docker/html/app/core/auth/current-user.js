/** @typedef {import('../contracts/types.js').UserProfile} UserProfile */

/** Usuario logueado en el panel, para que cada sección ajuste lo que muestra según el rol. */
/** @type {UserProfile | null} */
let currentUser = null;

/** @param {UserProfile | null} user */
export function setCurrentUser(user) {
  currentUser = user;
}

/** @returns {UserProfile | null} */
export function getCurrentUser() {
  return currentUser;
}

export function isStaffUser() {
  return currentUser?.role === 'recepcion';
}

/** Sucursal a la que está limitada recepción (null si ve todas). */
export function staffBranchId() {
  return isStaffUser() ? currentUser?.branch_id ?? null : null;
}

/**
 * Recepción anula solo sus propios movimientos del día; el admin, cualquiera de una caja abierta.
 * @param {{ created_by?: number|null, paid_on?: string }} movement
 * @param {string} today aaaa-mm-dd
 */
export function canVoidMovement(movement, today) {
  if (!isStaffUser()) return true;
  return movement.created_by === currentUser?.id && movement.paid_on === today;
}
