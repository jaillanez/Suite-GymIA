import { initMemberDashboardPage } from '../domains/training/dashboard/member-dashboard-page.js';
import { createEventBus } from '../infrastructure/events/event-bus.js';
import { initTopbarController } from '../shell/topbar-controller.js';
import { initNotificationsCenter } from '../shell/notifications-center.js';

document.addEventListener('DOMContentLoaded', () => {
  const eventBus = createEventBus();
  initTopbarController(eventBus);
  initNotificationsCenter(eventBus);
  initMemberDashboardPage({ eventBus });
});
