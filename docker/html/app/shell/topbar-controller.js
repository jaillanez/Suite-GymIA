import { APP_EVENTS } from '../core/events/event-types.js';
import { PAGE_META } from './page-meta.js';

function renderTitle(page) {
  const target = document.getElementById('page-title');
  if (!target) {
    return;
  }

  const meta = PAGE_META[page] || PAGE_META.dashboard;
  target.innerHTML = `${meta.title} <span>${meta.accent}</span>`;
}

export function initTopbarController(eventBus) {
  renderTitle('dashboard');

  eventBus?.on(APP_EVENTS.PAGE_CHANGED, ({ page }) => {
    renderTitle(page);
  });
}
