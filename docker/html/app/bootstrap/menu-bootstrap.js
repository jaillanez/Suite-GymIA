import { initMemberDashboardPage } from '../domains/training/dashboard/member-dashboard-page.js';
import { createEventBus } from '../infrastructure/events/event-bus.js';

document.addEventListener('DOMContentLoaded', () => {
  const eventBus = createEventBus();
  initMemberDashboardPage({ eventBus });
});
