import { BRAND } from '../core/brand.js';
/** @typedef {import('../core/contracts/types.js').AppPageId} AppPageId */

/** @type {Record<AppPageId, {title: string, accent: string}>} */
export const PAGE_META = {
  dashboard: { title: 'Dashboard', accent: BRAND.appName },
  gymia: { title: 'Asistente', accent: BRAND.assistantName },
  rutinas: { title: 'Rutinas', accent: 'Entrenamiento' },
  progreso: { title: 'Progreso', accent: 'Personal' },
  turnos: { title: 'Turnos', accent: 'Reservas' },
  facturacion: { title: 'Facturación', accent: 'Pagos' },
  acceso: { title: 'Control', accent: 'Acceso' },
  perfil: { title: 'Perfil', accent: 'Cuenta' },
  'admin-dashboard': { title: 'Panel', accent: 'Admin' },
  'admin-users': { title: 'Clientes', accent: 'Admin' },
  'admin-invoices': { title: 'Facturas', accent: 'Admin' },
  'admin-schedules': { title: 'Configuración de clases', accent: 'Admin' },
  'admin-gym-config': { title: 'Gimnasio', accent: 'Configuración' },
};
