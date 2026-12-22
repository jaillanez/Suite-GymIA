import { clearSession, getToken, requireSession } from '../../../core/auth/session.js';
import { apiCall } from '../../../infrastructure/http/api-client.js';
import { createGymSidebarHandlers } from '../../core/tenant/gym-sidebar.js';
import { createUserContextHandlers } from '../../core/auth/user-context.js';
import { createGymiaChatHandlers } from '../../engagement/gymia-chat/chat-service.js';
import { createAdminPanelsHandlers } from '../../admin/management/admin-panels.js';
import { createClassBookingsHandlers } from '../../admin/management/class-bookings.js';
import { createCashHandlers } from '../../admin/management/cash.js';
import { createAssistantChatHandlers } from '../../admin/management/assistant-chat.js';
import { createOverviewHandlers } from '../../admin/management/overview-page.js';
import { createRemindersHandlers } from '../../admin/management/reminders.js';
import { createInstructorsHandlers } from '../../admin/management/instructors.js';
import { createDriftHandlers } from '../../admin/management/drift.js';
import { createBirthdaysHandlers } from '../../admin/management/birthdays.js';
import { createStaffHandlers } from '../../admin/management/staff.js';
import { createMembershipTypesHandlers } from '../../admin/management/membership-types.js';
import { createTrainingSectionHandlers } from '../member/training-sections.js';
import { createProfileSectionHandlers } from '../../core/profile/profile-section.js';
import { createBillingSectionHandlers } from '../../billing/member/billing-section.js';
import { createGymConfigSectionHandlers } from '../../core/tenant/gym-config-section.js';
import { buildMenu } from '../../../shell/menu-shell.js';
import { registerWindowActions } from '../../../shell/window-actions.js';
import { createDashboardRouter } from '../../../router/dashboard-router.js';
import { APP_EVENTS } from '../../../core/events/event-types.js';

const API_URL = '/api';

function formatDate(dateStr) {
    // Una fecha sin hora (aaaa-mm-dd) se lee en UTC y en Argentina mostraría el día anterior.
    const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(dateStr) ? `${dateStr}T00:00:00` : dateStr);
    return date.toLocaleDateString('es-AR', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function initMemberDashboardPage({ eventBus }) {
    const { loadGymSidebarConfig } = createGymSidebarHandlers({ apiCall });
    const { sendToGymIA, sendQuickToGymIA, initGymIAChat } = createGymiaChatHandlers({ apiBasePath: API_URL, eventBus });
    const {
        loadAdminUsers,
        loadAdminInvoices,
        loadAdminSchedules,
    } = createAdminPanelsHandlers({ apiCall, formatDate, navigate: navigateTo });
    const { loadAdminBookings } = createClassBookingsHandlers({ apiCall });
    const { loadAdminCash } = createCashHandlers({ apiCall });
    const { loadAdminAssistant } = createAssistantChatHandlers({ apiCall });
    const { loadAdminDashboard } = createOverviewHandlers({ apiCall, navigate: navigateTo });
    const { loadAdminReminders } = createRemindersHandlers({ apiCall });
    const { loadAdminInstructors } = createInstructorsHandlers({ apiCall });
    const { loadAdminDrift } = createDriftHandlers({ apiCall });
    const { loadAdminBirthdays } = createBirthdaysHandlers({ apiCall });
    const { loadAdminStaff } = createStaffHandlers({ apiCall });
    const { loadMembershipTypes } = createMembershipTypesHandlers({ apiCall });

    const {
        loadDashboard,
        loadRutinas,
        loadTurnos,
        loadProgreso,
        generarQR,
    } = createTrainingSectionHandlers({ apiCall, formatDate });

    let userContext;
    const { loadPerfil } = createProfileSectionHandlers({
        apiCall,
        formatDate,
        eventBus,
        onProfileUpdated: () => userContext?.loadUserProfile(),
    });
    const { loadFacturacion } = createBillingSectionHandlers({ apiCall, formatDate });
    const {
        handleLogoUpload,
        copyBookingUrl,
        loadGymConfig,
    } = createGymConfigSectionHandlers({
        apiCall,
        apiBasePath: API_URL,
        getToken,
        eventBus,
    });
    userContext = createUserContextHandlers({
        apiCall,
        buildMenu,
        clearSession,
        eventBus,
    });

    async function loadDashboardPage() {
        await loadGymSidebarConfig();
        await loadDashboard();
    }

    const showPage = createDashboardRouter({
        loadDashboardPage,
        loadFacturacion,
        loadAdminDashboard,
        loadAdminUsers,
        loadAdminBookings,
        loadAdminCash,
        loadAdminAssistant,
        loadAdminReminders,
        loadAdminInstructors,
        loadAdminDrift,
        loadAdminBirthdays,
        loadAdminStaff,
        loadMembershipTypes,
        loadAdminInvoices,
        loadAdminSchedules,
        loadGymConfig,
        loadRutinas,
        loadTurnos,
        loadProgreso,
        loadPerfil,
        getCurrentUserRole: userContext.getCurrentUserRole,
        eventBus,
    });

    registerWindowActions({
        showPage,
        logout: userContext.logout,
        sendToGymIA,
        sendQuickToGymIA,
        generarQR,
        copyBookingUrl,
        handleLogoUpload,
    });

    function getInitialPageFromQuery(role) {
        const params = new URLSearchParams(window.location.search);
        const requestedPage = params.get('page');
        const allowedPagesByRole = {
            recepcion: new Set(['admin-bookings', 'admin-users', 'admin-cash', 'admin-assistant', 'admin-reminders', 'admin-drift', 'admin-birthdays', 'admin-instructors']),
            admin: new Set(['admin-dashboard', 'admin-users', 'admin-bookings', 'admin-cash', 'admin-assistant', 'admin-reminders', 'admin-drift', 'admin-birthdays', 'admin-instructors', 'admin-staff', 'admin-memberships', 'admin-invoices', 'admin-schedules', 'admin-gym-config', 'gymia']),
            cliente: new Set(['dashboard', 'gymia', 'turnos', 'perfil', 'rutinas', 'progreso', 'facturacion', 'acceso']),
        };
        const allowedPages = allowedPagesByRole[role] || allowedPagesByRole.cliente;
        const fallbackPage = { admin: 'admin-dashboard', recepcion: 'admin-bookings' }[role] || 'dashboard';
        return allowedPages.has(requestedPage) ? requestedPage : fallbackPage;
    }

    function getMenuItemForPage(page) {
        return document.querySelector(`.nav-item[onclick*="showPage('${page}'"]`);
    }

    // Navegación programática (p. ej. desde las tarjetas del Panel Admin): marca también el ítem del menú.
    function navigateTo(page) {
        showPage(page, getMenuItemForPage(page));
    }

    async function bootstrapDashboard() {
        if (!requireSession('index.html')) {
            return;
        }

        await userContext.loadUserProfile();
        const gymSettings = await loadGymSidebarConfig();
        await initGymIAChat();
        const role = userContext.getCurrentUserRole();

        // Sin gimnasio creado el resto del panel no tiene datos: primero hay que configurarlo.
        const gymMissing = role === 'admin' && gymSettings && !gymSettings.gym_subdomain;
        showSetupBanner(gymMissing);
        const initialPage = gymMissing ? 'admin-gym-config' : getInitialPageFromQuery(role);
        if (initialPage === 'dashboard') {
            await loadDashboard();
            eventBus?.emit(APP_EVENTS.PAGE_CHANGED, { page: 'dashboard' });
        } else {
            showPage(initialPage, getMenuItemForPage(initialPage));
        }

        const today = new Date();
        document.getElementById('current-date').textContent = '📅 ' + today.toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    }

    function showSetupBanner(visible) {
        let banner = document.getElementById('setup-banner');
        if (!visible) {
            banner?.remove();
            return;
        }
        if (banner) return;
        banner = document.createElement('div');
        banner.id = 'setup-banner';
        banner.setAttribute('role', 'status');
        banner.style.cssText = 'margin:20px 32px 0; padding:14px 18px; border-radius:12px; background:#fff4e0; border:1px solid #f0c27a; color:#5a3b00; font-size:14px; line-height:1.5;';
        banner.innerHTML = '<strong>Primero creá tu gimnasio.</strong> Completá el nombre y la dirección de la página de reservas, y tocá «Guardar configuración». Después se habilitan Alumnos, Turnos, Caja y el resto del panel.';
        document.getElementById('main-content')?.before(banner);
    }

    eventBus?.on(APP_EVENTS.TENANT_CONFIG_UPDATED, async () => {
        const settings = await loadGymSidebarConfig();
        if (settings?.gym_subdomain) showSetupBanner(false);
    });

    bootstrapDashboard();
}
