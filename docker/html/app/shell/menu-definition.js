import { BRAND } from '../core/brand.js';
/** @typedef {import('../core/contracts/types.js').AppPageId} AppPageId */

/**
 * @typedef {{
 *   type: 'section'|'item',
 *   label: string,
 *   page?: AppPageId,
 *   icon?: string,
 *   badge?: string,
 *   badgeId?: string,
 *   roles?: Array<'cliente'|'admin'|'recepcion'>,
 * }} MenuEntry
 */

/** @type {MenuEntry[]} */
export const MENU_ENTRIES = [
  { type: 'section', label: 'Principal', roles: ['cliente', 'admin'] },
  { type: 'item', label: 'Dashboard', page: 'dashboard', icon: '🏠', roles: ['cliente'] },
  { type: 'item', label: BRAND.assistantName, page: 'gymia', icon: '🤖', badge: 'IA', roles: ['cliente'] },
  // Para el admin la misma sección muestra los pedidos de ayuda de los alumnos.
  { type: 'item', label: 'Mensajes de alumnos', page: 'gymia', icon: '💬', roles: ['admin'] },

  { type: 'section', label: 'Entrenamiento', roles: ['cliente'] },
  { type: 'item', label: 'Rutinas', page: 'rutinas', icon: '🏋️', roles: ['cliente'] },
  { type: 'item', label: 'Mi Progreso', page: 'progreso', icon: '📊', roles: ['cliente'] },
  {
    type: 'item',
    label: 'Turnos',
    page: 'turnos',
    icon: '📅',
    badge: '0',
    badgeId: 'turnos-badge',
    roles: ['cliente'],
  },

  { type: 'section', label: 'Cuenta', roles: ['cliente'] },
  { type: 'item', label: 'Facturación', page: 'facturacion', icon: '💳', roles: ['cliente'] },
  { type: 'item', label: 'Control Acceso', page: 'acceso', icon: '🧾', roles: ['cliente'] },
  { type: 'item', label: 'Perfil', page: 'perfil', icon: '⚙️', roles: ['cliente'] },

  { type: 'section', label: 'Administración', roles: ['admin'] },
  { type: 'section', label: 'Recepción', roles: ['recepcion'] },
  { type: 'item', label: 'Resumen', page: 'admin-dashboard', icon: '📊', roles: ['admin'] },
  { type: 'item', label: `Pedile a ${BRAND.assistantName}`, page: 'admin-assistant', icon: '✨', badge: 'IA', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Alumnos', page: 'admin-users', icon: '👥', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Turnos', page: 'admin-bookings', icon: '📅', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Avisos', page: 'admin-reminders', icon: '🔔', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Se están alejando', page: 'admin-drift', icon: '🌱', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Cumpleaños', page: 'admin-birthdays', icon: '🎂', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Profesores', page: 'admin-instructors', icon: '🧑‍🏫', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Caja', page: 'admin-cash', icon: '💵', roles: ['admin', 'recepcion'] },
  { type: 'item', label: 'Equipo', page: 'admin-staff', icon: '🧑‍💼', roles: ['admin'] },
  { type: 'item', label: 'Abonos', page: 'admin-memberships', icon: '🎟️', roles: ['admin'] },
  { type: 'item', label: 'Facturas', page: 'admin-invoices', icon: '📋', roles: ['admin'] },
  { type: 'item', label: 'Configuración de clases', page: 'admin-schedules', icon: '⚙️', roles: ['admin'] },
  { type: 'item', label: 'Config. Gimnasio', page: 'admin-gym-config', icon: '🏢', roles: ['admin'] },
];

/**
 * Barra de abajo en el celular: las secciones de todos los días por rol; el resto queda en «Más».
 * @type {Record<'cliente'|'admin'|'recepcion', Array<{ page: AppPageId, label: string, icon: string }>>}
 */
export const MOBILE_TABS = {
  admin: [
    { page: 'admin-dashboard', label: 'Resumen', icon: '📊' },
    { page: 'admin-bookings', label: 'Turnos', icon: '📅' },
    { page: 'admin-users', label: 'Alumnos', icon: '👥' },
    { page: 'admin-cash', label: 'Caja', icon: '💵' },
  ],
  recepcion: [
    { page: 'admin-bookings', label: 'Turnos', icon: '📅' },
    { page: 'admin-users', label: 'Alumnos', icon: '👥' },
    { page: 'admin-reminders', label: 'Avisos', icon: '🔔' },
    { page: 'admin-cash', label: 'Caja', icon: '💵' },
  ],
  cliente: [
    { page: 'dashboard', label: 'Inicio', icon: '🏠' },
    { page: 'turnos', label: 'Turnos', icon: '📅' },
    { page: 'gymia', label: BRAND.assistantName, icon: '🤖' },
    { page: 'perfil', label: 'Perfil', icon: '⚙️' },
  ],
};
