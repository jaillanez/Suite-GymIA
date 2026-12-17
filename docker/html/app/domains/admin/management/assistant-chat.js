import { BRAND } from "../../../core/brand.js";

const MAX_HISTORY = 20;
const SUGGESTIONS = [
  "¿Quién vence esta semana?",
  "¿Cómo viene la caja de hoy?",
  "¿Qué lugares quedan mañana a la tarde?",
  "Cobrale a … el abono en efectivo",
];
const BTN_PRIMARY = "padding:8px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600; font:inherit; font-size:13px;";
const BTN_SECONDARY = "padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font:inherit; font-size:13px;";

/**
 * Sección "Pedile a Alma": consultas y acciones del estudio en lenguaje natural.
 * Lo que cambia datos llega como propuesta y solo se hace al tocar "Confirmar".
 * @param {{ apiCall: Function }} deps
 */
export function createAssistantChatHandlers({ apiCall }) {
  /** @type {{role: 'user'|'assistant', content: string}[]} */
  const history = [];
  let busy = false;
  let els = null;

  function el(tag, style = "", text = "") {
    const node = document.createElement(tag);
    if (style) node.style.cssText = style;
    if (text) node.textContent = text;
    return node;
  }

  function remember(role, content) {
    history.push({ role, content });
    if (history.length > MAX_HISTORY) history.splice(0, history.length - MAX_HISTORY);
  }

  function scrollDown() {
    els.messages.scrollTop = els.messages.scrollHeight;
  }

  function bubble(text, isUser = false) {
    const node = el("div", "white-space:pre-wrap; max-width:85%;" + (isUser ? " align-self:flex-end;" : ""), text);
    node.className = `chat-bubble${isUser ? " user" : ""}`;
    els.messages.appendChild(node);
    scrollDown();
    return node;
  }

  function proposalCard(proposal) {
    const card = el("div", "border:1px solid var(--teal); border-radius:12px; padding:12px 14px; background:rgba(26,95,102,0.08); max-width:85%;");
    card.appendChild(el("div", "font-size:11px; text-transform:uppercase; font-weight:700; color:var(--teal); margin-bottom:6px;", "Para confirmar"));
    card.appendChild(el("div", "font-size:13px; line-height:1.5; margin-bottom:10px;", proposal.summary));
    const actions = el("div", "display:flex; gap:8px; align-items:center; flex-wrap:wrap;");
    const confirm = el("button", BTN_PRIMARY, "Confirmar");
    const cancel = el("button", BTN_SECONDARY, "Cancelar");
    const status = el("div", "font-size:13px;");
    confirm.type = cancel.type = "button";
    actions.append(confirm, cancel);
    card.append(actions, status);

    async function decide(kind) {
      confirm.disabled = cancel.disabled = true;
      status.textContent = kind === "confirm" ? "Haciéndolo…" : "";
      const result = await apiCall(`/v1/admin/assistant/actions/${encodeURIComponent(proposal.id)}/${kind}`, { method: "POST" });
      if (!result) return;
      const ok = !result.error && result.success !== false;
      const message = result.message || result.error || "No se pudo completar.";
      actions.remove();
      status.textContent = kind === "cancel" && ok ? "Cancelado: no se hizo nada." : `${ok ? "✅" : "❌"} ${message}`;
      status.style.color = ok ? "var(--text)" : "#c0392b";
      remember("assistant", kind === "cancel" && ok ? `(Cancelado: ${proposal.summary})` : `${ok ? "" : "No se pudo: "}${message}`);
    }

    confirm.addEventListener("click", () => decide("confirm"));
    cancel.addEventListener("click", () => decide("cancel"));
    els.messages.appendChild(card);
    scrollDown();
  }

  async function send(text) {
    const message = (text ?? els.input.value).trim();
    if (!message || busy) return;
    busy = true;
    els.send.disabled = true;
    els.input.value = "";
    bubble(message, true);
    remember("user", message);
    const waiting = bubble("Pensando…");

    const result = await apiCall("/v1/admin/assistant/chat", {
      method: "POST",
      body: JSON.stringify({ messages: history }),
      timeoutMs: 120000,
    });
    busy = false;
    els.send.disabled = false;
    if (!result) return;
    if (result.error) {
      waiting.textContent = `⚠️ ${result.error}`;
      history.pop(); // Lo que no se respondió no queda en la conversación: se puede volver a mandar.
      els.input.value = message;
      return;
    }
    waiting.textContent = result.reply;
    remember("assistant", result.reply);
    (result.proposals || []).forEach(proposalCard);
    els.input.focus();
  }

  function render(root) {
    root.innerHTML = "";
    const intro = el("div", "font-size:13px; color:var(--text-muted); margin-bottom:12px; line-height:1.5;",
      `Escribile a ${BRAND.assistantName} como le escribirías a alguien del estudio. Puede buscar alumnos, ver clases, caja y vencimientos. ` +
      "Si le pedís cobrar, dar de alta, asignar un abono o anotar en una clase, te muestra lo que va a hacer y lo hace solo cuando tocás Confirmar.");
    const messages = el("div", "background:var(--bg3); border-radius:12px; padding:16px; min-height:320px; max-height:60vh; overflow-y:auto; display:flex; flex-direction:column; gap:10px;");
    const chips = el("div");
    chips.className = "chat-quick-actions";
    SUGGESTIONS.forEach((suggestion) => {
      const chip = el("button", "", suggestion);
      chip.type = "button";
      chip.className = "chat-chip";
      chip.addEventListener("click", () => {
        if (suggestion.includes("…")) {
          els.input.value = suggestion.replace("…", "").replace("  ", " ");
          els.input.focus();
        } else {
          send(suggestion);
        }
      });
      chips.appendChild(chip);
    });
    const row = el("div");
    row.className = "chat-input-row";
    const input = el("textarea", "flex:1; resize:vertical; min-height:44px; max-height:160px; font:inherit;");
    input.className = "chat-input";
    input.rows = 2;
    input.placeholder = `Ej.: anotá a Laura Pérez en la clase de mañana a las 18`;
    input.setAttribute("aria-label", `Mensaje para ${BRAND.assistantName}`);
    const sendButton = el("button", "", "↗");
    sendButton.type = "button";
    sendButton.className = "chat-send";
    sendButton.setAttribute("aria-label", "Enviar");
    row.append(input, sendButton);
    root.append(intro, messages, chips, row);
    els = { messages, input, send: sendButton };

    sendButton.addEventListener("click", () => send());
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        send();
      }
    });
    const hello = el("div", "max-width:85%;", `¡Hola! Soy ${BRAND.assistantName}. ¿En qué te ayudo?`);
    hello.className = "chat-bubble";
    messages.appendChild(hello);
  }

  function loadAdminAssistant() {
    const root = document.getElementById("admin-assistant");
    if (!root) return;
    // La conversación se conserva al ir y volver de otras secciones.
    if (!els || !root.contains(els.messages)) render(root);
    els.input.focus();
  }

  return { loadAdminAssistant };
}
