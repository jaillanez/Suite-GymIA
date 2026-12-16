import { BRAND } from "../../../core/brand.js";
import { APP_EVENTS } from '../../../core/events/event-types.js';
import { getToken } from '../../../core/auth/session.js';

export function createGymiaChatHandlers({ apiBasePath = '/api', eventBus } = {}) {
  let currentUser = null;
  let selectedConversationId = null;
  let inboxPollTimer = null;

  async function fetchWithAuth(path, options = {}) {
    const token = getToken();
    const response = await fetch(`${apiBasePath}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    });
    const payload = await response.json().catch(() => ({}));
    return { ok: response.ok, payload };
  }

  async function ensureCurrentUser() {
    if (currentUser) {
      return currentUser;
    }
    const result = await fetchWithAuth('/auth/me');
    if (!result.ok) {
      return null;
    }
    currentUser = result.payload;
    return currentUser;
  }

  function getChatContainer() {
    return document.getElementById('chat-messages');
  }

  function appendBubble(text, isUser = false) {
    const container = getChatContainer();
    if (!container) {
      return null;
    }
    const bubble = document.createElement('div');
    bubble.className = `chat-bubble${isUser ? ' user' : ''}`;
    bubble.textContent = text;
    container.appendChild(bubble);
    container.scrollTop = container.scrollHeight;
    return bubble;
  }

  function renderSupportPanel(contentHtml = '') {
    const panel = document.getElementById('gymia-support-panel');
    if (!panel) {
      return;
    }
    if (!contentHtml) {
      panel.style.display = 'none';
      panel.innerHTML = '';
      return;
    }
    panel.style.display = 'block';
    panel.innerHTML = contentHtml;
  }

  async function loadConversationMessages(conversationId) {
    const container = getChatContainer();
    if (!container) {
      return;
    }
    const result = await fetchWithAuth(`/gymia/support/conversations/${conversationId}/messages`);
    if (!result.ok) {
      appendBubble('❌ No se pudieron cargar los mensajes de ayuda.');
      return;
    }

    container.innerHTML = '';
    const messages = result.payload?.messages || [];
    if (!messages.length) {
      appendBubble('Todavía no hay mensajes en esta conversación.');
      return;
    }

    messages.forEach((message) => {
      const isUserMessage = currentUser && Number(message.sender_user_id) === Number(currentUser.id);
      appendBubble(`${message.sender_name}: ${message.message}`, isUserMessage);
    });
  }

  async function loadSupportInbox() {
    const user = await ensureCurrentUser();
    if (!user) {
      return;
    }

    const result = await fetchWithAuth('/gymia/support/conversations');
    if (!result.ok) {
      return;
    }

    const conversations = result.payload?.conversations || [];

    if (user.role === 'admin') {
      if (!conversations.length) {
        renderSupportPanel('<div style="font-size:12px; color:var(--text-muted);">Sin solicitudes de ayuda del gimnasio.</div>');
        return;
      }

      const chips = conversations
        .map(
          (conversation) => `
            <button class="chat-chip" style="margin-right:6px; margin-bottom:6px;" onclick="selectSupportConversation(${conversation.id})">
              ${conversation.client_user?.name || 'Cliente'}
            </button>
          `,
        )
        .join('');
      renderSupportPanel(`
        <div style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">Solicitudes de ayuda del gimnasio</div>
        <div>${chips}</div>
      `);

      if (!selectedConversationId && conversations.length) {
        selectedConversationId = conversations[0].id;
        await loadConversationMessages(selectedConversationId);
      }
      return;
    }

    const activeConversation = conversations.find((conversation) => conversation.status === 'open') || null;
    if (activeConversation) {
      selectedConversationId = activeConversation.id;
      renderSupportPanel('<div style="font-size:12px; color:var(--text-muted);">Modo ayuda activo. Tus mensajes irán a soporte humano.</div>');
      await loadConversationMessages(selectedConversationId);
    } else {
      selectedConversationId = null;
      renderSupportPanel('');
    }
  }

  async function startHelpFlow(helpType) {
    const result = await fetchWithAuth('/gymia/support/conversations', {
      method: 'POST',
      body: JSON.stringify({ help_type: helpType }),
    });

    if (!result.ok) {
      appendBubble(result.payload?.error || '❌ No se pudo iniciar la ayuda.');
      return;
    }

    const conversation = result.payload?.conversation;
    if (!conversation?.id) {
      appendBubble('❌ No se pudo abrir la conversación de ayuda.');
      return;
    }

    selectedConversationId = conversation.id;
    const supportLabel = helpType === 'technical' ? 'Asistencia técnica (desarrolladores)' : 'Gimnasio';
    appendBubble(`✅ Ayuda iniciada con ${supportLabel}. A partir de ahora te responderá una persona.`);
    await loadConversationMessages(selectedConversationId);
    await loadSupportInbox();
  }

  function showHelpOptions() {
    appendBubble('Seleccioná el tipo de ayuda que necesitás:');
    renderSupportPanel(`
      <div style="display:flex; flex-wrap:wrap; gap:8px;">
        <button class="chat-chip" onclick="startSupportHelp('technical')">Asistencia técnica</button>
        <button class="chat-chip" onclick="startSupportHelp('gym')">Gimnasio</button>
      </div>
      <div style="margin-top:8px; font-size:12px; color:var(--text-muted);">En modo ayuda la IA no interviene.</div>
    `);
  }

  async function sendToGymIA(customMessage) {
    const input = document.getElementById("gymia-input");
    const msg = (customMessage || input.value || '').trim();
    if (!msg) {
      return;
    }

    const user = await ensureCurrentUser();
    if (!user) {
      appendBubble('⚠️ Sesión inválida. Volvé a iniciar sesión.');
      return;
    }

    appendBubble(msg, true);
    eventBus?.emit(APP_EVENTS.CHAT_MESSAGE_SENT, { message: msg });
    input.value = "";

    if (msg.toLowerCase() === 'ayuda') {
      showHelpOptions();
      return;
    }

    if (selectedConversationId) {
      const supportResponse = await fetchWithAuth(`/gymia/support/conversations/${selectedConversationId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ message: msg }),
      });
      if (!supportResponse.ok) {
        appendBubble(supportResponse.payload?.error || '❌ No se pudo enviar el mensaje de ayuda.');
        return;
      }
      await loadConversationMessages(selectedConversationId);
      await loadSupportInbox();
      return;
    }

    const loadingBubble = appendBubble('⏳ Procesando consulta...');

    try {
      const response = await fetch(`${apiBasePath}/gymia/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${getToken()}`,
        },
        body: JSON.stringify({ message: msg }),
      });

      const data = await response.json();
      loadingBubble.textContent = data.response || "No pude generar una respuesta.";

      if (data.error === "missing_api_key") {
        loadingBubble.textContent = `⚠️ ${BRAND.assistantName} no está configurada. Contactá al administrador.`;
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

  async function selectSupportConversation(conversationId) {
    selectedConversationId = Number(conversationId || 0) || null;
    if (!selectedConversationId) {
      return;
    }
    await loadConversationMessages(selectedConversationId);
  }

  async function startSupportHelp(helpType) {
    await startHelpFlow(helpType);
  }

  async function initGymIAChat() {
    await ensureCurrentUser();
    await loadSupportInbox();
    if (inboxPollTimer) {
      clearInterval(inboxPollTimer);
    }
    inboxPollTimer = setInterval(() => {
      loadSupportInbox();
      if (selectedConversationId) {
        loadConversationMessages(selectedConversationId);
      }
    }, 12000);
    window.selectSupportConversation = selectSupportConversation;
    window.startSupportHelp = startSupportHelp;
  }

  return { sendToGymIA, sendQuickToGymIA, initGymIAChat };
}
