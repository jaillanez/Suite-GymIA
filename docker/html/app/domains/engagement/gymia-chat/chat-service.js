import { APP_EVENTS } from '../../../core/events/event-types.js';

export function createGymiaChatHandlers({ apiBasePath = '/api', eventBus } = {}) {
  async function sendToGymIA(customMessage) {
    const input = document.getElementById("gymia-input");
    const msg = (customMessage || input.value || '').trim();
    if (!msg) {
      return;
    }

    const container = document.getElementById("chat-messages");
    container.innerHTML += `<div class="chat-bubble user">${msg}</div>`;
    eventBus?.emit(APP_EVENTS.CHAT_MESSAGE_SENT, { message: msg });
    const loadingBubble = document.createElement("div");
    loadingBubble.className = "chat-bubble";
    loadingBubble.textContent = "⏳ Procesando consulta...";
    container.appendChild(loadingBubble);
    input.value = "";

    try {
      const response = await fetch(`${apiBasePath}/gymia/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg }),
      });

      const data = await response.json();
      loadingBubble.textContent = data.response || "No pude generar una respuesta.";

      if (data.error === "missing_api_key") {
        loadingBubble.textContent = "⚠️ GymIA no está configurado. Contacta al administrador.";
      }
      eventBus?.emit(APP_EVENTS.CHAT_MESSAGE_RECEIVED, { response: loadingBubble.textContent });
    } catch (_error) {
      loadingBubble.textContent = "❌ Error de conexión. Intenta de nuevo.";
      eventBus?.emit(APP_EVENTS.CHAT_MESSAGE_RECEIVED, { response: loadingBubble.textContent, error: true });
    }
  }

  function sendQuickToGymIA(message) {
    sendToGymIA(message);
  }

  return { sendToGymIA, sendQuickToGymIA };
}
