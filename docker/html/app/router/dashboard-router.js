import { canAccessPage } from '../core/auth/authorization.js';
import { APP_EVENTS } from '../core/events/event-types.js';
import { markActiveTab } from '../shell/menu-shell.js';

export function createDashboardRouter(handlers) {
  function activateSection(sectionId) {
    const section = document.getElementById(sectionId);
    if (section) section.classList.add('active');
  }

  return function showPage(page, triggerElement) {
    if (!canAccessPage(handlers.getCurrentUserRole(), page)) {
      return;
    }
    markActiveTab(page);
    window.scrollTo(0, 0);

    document.querySelectorAll('.nav-item').forEach((item) => item.classList.remove('active'));
    const eventTarget = triggerElement || window.event?.currentTarget;
    if (eventTarget) {
      eventTarget.classList.add('active');
    }

    document.getElementById('main-content').style.display = page === 'dashboard' ? 'block' : 'none';
    document.querySelectorAll('.page-section').forEach((section) => section.classList.remove('active'));

    if (page === 'dashboard') {
      handlers.loadDashboardPage();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'facturacion') {
      handlers.loadFacturacion();
    }
    if (page === 'admin-dashboard') {
      activateSection('section-admin-dashboard');
      handlers.loadAdminDashboard();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-users') {
      activateSection('section-admin-users');
      handlers.loadAdminUsers();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-bookings') {
      activateSection('section-admin-bookings');
      handlers.loadAdminBookings();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-cash') {
      activateSection('section-admin-cash');
      handlers.loadAdminCash();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-assistant') {
      activateSection('section-admin-assistant');
      handlers.loadAdminAssistant();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-reminders') {
      activateSection('section-admin-reminders');
      handlers.loadAdminReminders();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-drift') {
      activateSection('section-admin-drift');
      handlers.loadAdminDrift();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-birthdays') {
      activateSection('section-admin-birthdays');
      handlers.loadAdminBirthdays();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-instructors') {
      activateSection('section-admin-instructors');
      handlers.loadAdminInstructors();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-staff') {
      activateSection('section-admin-staff');
      handlers.loadAdminStaff();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-memberships') {
      activateSection('section-admin-memberships');
      handlers.loadMembershipTypes();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-invoices') {
      activateSection('section-admin-invoices');
      handlers.loadAdminInvoices();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-schedules') {
      activateSection('section-admin-schedules');
      handlers.loadAdminSchedules();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }
    if (page === 'admin-gym-config') {
      const section = document.getElementById('section-admin-gym-config');
      if (section) section.classList.add('active');
      handlers.loadGymConfig();
      handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
      return;
    }

    const section = document.getElementById(`section-${page}`);
    if (section) section.classList.add('active');

    if (page === 'rutinas') handlers.loadRutinas();
    if (page === 'turnos') handlers.loadTurnos();
    if (page === 'progreso') handlers.loadProgreso();
    if (page === 'perfil') handlers.loadPerfil();

    handlers.eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page });
  };
}
