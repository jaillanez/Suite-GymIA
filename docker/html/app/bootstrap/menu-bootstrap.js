import { applyBrand } from '../core/brand.js';
import { initMemberDashboardPage } from '../domains/training/dashboard/member-dashboard-page.js';
import { createEventBus } from '../infrastructure/events/event-bus.js';
import { initTopbarController } from '../shell/topbar-controller.js';
import { initNotificationsCenter } from '../shell/notifications-center.js';
import { renewSessionIfNeeded } from '../infrastructure/http/session-renewal.js';

document.addEventListener('DOMContentLoaded', () => {
  applyBrand();
  const prefix = document.getElementById('gym-subdomain-prefix');
  if (prefix) prefix.textContent = `${window.location.host}/`;
  const eventBus = createEventBus();
  initTopbarController(eventBus);
  initNotificationsCenter(eventBus);
  initMemberDashboardPage({ eventBus });
  renewSessionIfNeeded();
});
