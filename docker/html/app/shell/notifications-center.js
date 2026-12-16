import { BRAND } from '../core/brand.js';
import { APP_EVENTS } from '../core/events/event-types.js';

const MAX_NOTIFICATIONS = 20;

export function initNotificationsCenter(eventBus) {
  const bellButton = document.getElementById('notif-btn');
  const dot = document.getElementById('notif-dot');
  const panel = document.getElementById('notif-panel');
  const list = document.getElementById('notif-list');
  const count = document.getElementById('notif-count');

  if (!bellButton || !dot || !panel || !list || !count) {
    return;
  }

  /** @type {Array<{text:string,time:string,seen:boolean}>} */
  const notifications = [];

  function formatTime() {
    return new Date().toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' });
  }

  function pushNotification(text) {
    notifications.unshift({ text, time: formatTime(), seen: false });
    if (notifications.length > MAX_NOTIFICATIONS) {
      notifications.pop();
    }
    render();
  }

  function markAllSeen() {
    notifications.forEach((entry) => {
      entry.seen = true;
    });
    render();
  }

  function render() {
    const unseen = notifications.filter((entry) => !entry.seen).length;
    dot.style.display = unseen > 0 ? 'block' : 'none';
    count.textContent = unseen > 0 ? `${unseen}` : '0';

    if (!notifications.length) {
      list.innerHTML = '<div class="notif-empty">Sin notificaciones recientes</div>';
      return;
    }

    list.innerHTML = notifications
      .map(
        (entry) => `
        <div class="notif-item ${entry.seen ? '' : 'new'}">
          <div class="notif-text">${entry.text}</div>
          <div class="notif-time">${entry.time}</div>
        </div>
      `,
      )
      .join('');
  }

  bellButton.addEventListener('click', () => {
    panel.classList.toggle('open');
    if (panel.classList.contains('open')) {
      markAllSeen();
    }
  });

  document.addEventListener('click', (event) => {
    if (!panel.classList.contains('open')) {
      return;
    }
    const target = event.target;
    if (target instanceof Node && !panel.contains(target) && !bellButton.contains(target)) {
      panel.classList.remove('open');
    }
  });

  eventBus?.on(APP_EVENTS.USER_LOADED, ({ user }) => {
    pushNotification(`Bienvenido/a ${user?.name || 'de nuevo'} 👋`);
  });

  eventBus?.on(APP_EVENTS.PAGE_CHANGED, ({ page }) => {
    const pageLabel = String(page || '').replace('admin-', 'admin ');
    pushNotification(`Vista abierta: ${pageLabel}`);
  });

  eventBus?.on(APP_EVENTS.PROFILE_UPDATED, () => {
    pushNotification('Perfil actualizado correctamente.');
  });

  eventBus?.on(APP_EVENTS.TENANT_CONFIG_UPDATED, () => {
    pushNotification('Configuración del gimnasio guardada.');
  });

  eventBus?.on(APP_EVENTS.CHAT_MESSAGE_RECEIVED, ({ error }) => {
    if (error) {
      pushNotification(`${BRAND.assistantName} no pudo responder. Intentá de nuevo.`);
      return;
    }
    pushNotification(`${BRAND.assistantName} respondió tu consulta.`);
  });

  render();
}
