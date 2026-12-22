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
  'admin-dashboard': { title: 'Resumen', accent: 'del estudio' },
  'admin-users': { title: 'Alumnos', accent: '' },
  'admin-bookings': { title: 'Turnos', accent: '' },
  'admin-cash': { title: 'Caja', accent: '' },
  'admin-assistant': { title: 'Pedile a', accent: BRAND.assistantName },
  'admin-reminders': { title: 'Avisos', accent: 'de clase' },
  'admin-drift': { title: 'Se están alejando', accent: 'alumnas para recuperar' },
  'admin-birthdays': { title: 'Cumpleaños', accent: 'de tus alumnas' },
  'admin-instructors': { title: 'Profesores', accent: 'y especialidades' },
  'admin-staff': { title: 'Equipo', accent: '' },
  'admin-memberships': { title: 'Abonos', accent: '' },
  'admin-invoices': { title: 'Facturas', accent: 'Admin' },
  'admin-schedules': { title: 'Configuración de clases', accent: 'Admin' },
  'admin-gym-config': { title: 'Gimnasio', accent: 'Configuración' },
};
