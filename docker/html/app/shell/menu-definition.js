/** @typedef {import('../core/contracts/types.js').AppPageId} AppPageId */

/**
 * @typedef {{
 *   type: 'section'|'item',
 *   label: string,
 *   page?: AppPageId,
 *   icon?: string,
 *   badge?: string,
 *   badgeId?: string,
 *   roles?: Array<'cliente'|'admin'>,
 * }} MenuEntry
 */

/** @type {MenuEntry[]} */
export const MENU_ENTRIES = [
  { type: 'section', label: 'Principal' },
  { type: 'item', label: 'Dashboard', page: 'dashboard', icon: '🏠', roles: ['cliente', 'admin'] },
  { type: 'item', label: 'GymIA Chat', page: 'gymia', icon: '🤖', badge: 'IA', roles: ['cliente', 'admin'] },

  { type: 'section', label: 'Entrenamiento' },
  { type: 'item', label: 'Rutinas', page: 'rutinas', icon: '🏋️', roles: ['cliente', 'admin'] },
  { type: 'item', label: 'Mi Progreso', page: 'progreso', icon: '📊', roles: ['cliente', 'admin'] },
  {
    type: 'item',
    label: 'Turnos',
    page: 'turnos',
    icon: '📅',
    badge: '0',
    badgeId: 'turnos-badge',
    roles: ['cliente', 'admin'],
  },

  { type: 'section', label: 'Cuenta' },
  { type: 'item', label: 'Facturación', page: 'facturacion', icon: '💳', roles: ['cliente', 'admin'] },
  { type: 'item', label: 'Control Acceso', page: 'acceso', icon: '🧾', roles: ['cliente', 'admin'] },
  { type: 'item', label: 'Perfil', page: 'perfil', icon: '⚙️', roles: ['cliente', 'admin'] },

  { type: 'section', label: 'Administración', roles: ['admin'] },
  { type: 'item', label: 'Panel Admin', page: 'admin-dashboard', icon: '📊', roles: ['admin'] },
  { type: 'item', label: 'Clientes', page: 'admin-users', icon: '👥', roles: ['admin'] },
  { type: 'item', label: 'Facturas', page: 'admin-invoices', icon: '📋', roles: ['admin'] },
  { type: 'item', label: 'Configuración de clases', page: 'admin-schedules', icon: '⚙️', roles: ['admin'] },
  { type: 'item', label: 'Config. Gimnasio', page: 'admin-gym-config', icon: '🏢', roles: ['admin'] },
];
