import { escapeHtml } from "../../../core/security/html.js";
import { avatar } from "./visual.js";

const SENT_KEY = "gymia_reminders_sent";
const KEEP_DAYS = 3;

function addDays(iso, days) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** Recordatorio de clase listo para mandar por WhatsApp. */
export function reminderMessage({ name, classType, when, time, gymName, branchName, cancelHours }) {
  const first = String(name || "").trim().split(/\s+/)[0] || "";
  const place = branchName ? `${gymName} (${branchName})` : gymName;
  const cancel = cancelHours > 0 ? `cancelala desde la app hasta ${cancelHours} h antes` : "cancelala desde la app";
  return `¡Hola ${first}! Te recordamos tu clase de ${classType} ${when} a las ${time} en ${place}. Si no podés venir, ${cancel} así liberás el lugar. ¡Te esperamos! 💪`;
}

/** Recordatorios ya mandados desde este dispositivo (se olvidan solos a los pocos días). */
function loadSent(today) {
  try {
    const saved = JSON.parse(localStorage.getItem(SENT_KEY) || "{}");
    const oldest = addDays(today, -KEEP_DAYS);
    return Object.fromEntries(Object.entries(saved).filter(([key]) => key.slice(0, 10) >= oldest));
  } catch (_error) {
    return {};
  }
}

/**
 * «Avisos»: recordatorio de clase por WhatsApp a cada anotado de hoy y mañana, con un toque por alumno.
 * No usa la API paga de WhatsApp: abre el chat con el mensaje escrito y la persona lo envía.
 * @param {{ apiCall: Function }} deps
 */
export function createRemindersHandlers({ apiCall }) {
  let sent = {};
  const root = () => document.getElementById("admin-reminders");

  async function loadAdminReminders() {
    if (!root()) return;
    root().innerHTML = '<div class="loading">Cargando avisos...</div>';
    const [first, settings, spots] = await Promise.all([
      apiCall("/v1/admin/class-sessions"), apiCall("/gym/settings"), apiCall("/v1/admin/spot-offers"),
    ]);
    if (!first?.sessions) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(first?.error || "No se pudieron cargar las clases.")}</p>`;
      return;
    }
    const tomorrow = await apiCall(`/v1/admin/class-sessions?date=${addDays(first.today, 1)}`);
    sent = loadSent(first.today);
    const gym = { name: settings?.gym_name || "el estudio", cancelHours: Number(settings?.cancel_without_penalty_hours || 0) };
    const days = [
      { label: "Hoy", when: "hoy", date: first.date, sessions: first.sessions.filter((s) => !s.started) },
      { label: "Mañana", when: "mañana", date: tomorrow?.date, sessions: tomorrow?.sessions || [] },
    ];
    render(days, gym, spots?.offers || [], first.today);
  }

  function render(days, gym, offers, today) {
    const items = days.flatMap((day) => day.sessions.flatMap((session) => session.bookings.map((booking) => ({ day, session, booking }))));
    const pending = items.filter(({ day, booking }) => !sent[`${day.date}:${booking.kind}:${booking.id}`]).length;
    const sample = items[0];
    const sampleText = sample ? reminderMessage({
      name: sample.booking.name, classType: sample.session.class_type, when: sample.day.when,
      time: sample.session.starts_at.slice(11, 16), gymName: gym.name, branchName: sample.session.branch_name, cancelHours: gym.cancelHours,
    }) : "";

    root().innerHTML = `
      <p style="font-size:13px; color:var(--text-muted); margin-bottom:14px; line-height:1.5;">
        Recordale la clase a cada alumno con un toque: se abre WhatsApp con el mensaje escrito y lo enviás vos.
        Así faltan menos y, si no pueden venir, cancelan a tiempo y liberan el lugar.
      </p>
      <div style="display:flex; gap:10px; flex-wrap:wrap; margin-bottom:16px;">
        <div style="flex:1; min-width:120px; padding:12px 14px; border:1px solid var(--border); border-radius:12px;">
          <div style="font-size:26px; font-weight:700;">${pending}</div><div style="font-size:12px; color:var(--text-muted);">por avisar (hoy y mañana)</div>
        </div>
        <div style="flex:1; min-width:120px; padding:12px 14px; border:1px solid var(--border); border-radius:12px;">
          <div style="font-size:26px; font-weight:700;">${items.length - pending}</div><div style="font-size:12px; color:var(--text-muted);">ya avisados</div>
        </div>
      </div>
      ${sample ? `
        <div style="margin-bottom:18px;">
          <div style="font-size:12px; font-weight:700; color:var(--text-muted); margin-bottom:6px;">Así le llega a ${escapeHtml(sample.booking.name.split(" ")[0])}</div>
          <div style="max-width:420px; padding:10px 12px; background:#e7f6e7; border-radius:12px 12px 12px 2px; font-size:13px; line-height:1.5;">${escapeHtml(sampleText)}</div>
        </div>` : ""}
      ${renderOffers(offers, today)}
      ${days.map((day) => `
        <h3 style="font-size:16px; margin:18px 0 8px;">${day.label}</h3>
        ${day.sessions.some((s) => s.bookings.length) ? day.sessions.filter((s) => s.bookings.length).map((session) => `
          <section style="border:1px solid var(--border); border-radius:12px; padding:10px 14px; margin-bottom:10px;">
            <div style="font-weight:700;">${escapeHtml(session.starts_at.slice(11, 16))} · ${escapeHtml(session.class_type)}${session.branch_name ? ` · ${escapeHtml(session.branch_name)}` : ""}</div>
            ${session.bookings.map((booking) => {
              const key = `${day.date}:${booking.kind}:${booking.id}`;
              const done = Boolean(sent[key]);
              const text = reminderMessage({ name: booking.name, classType: session.class_type, when: day.when,
                time: session.starts_at.slice(11, 16), gymName: gym.name, branchName: session.branch_name, cancelHours: gym.cancelHours });
              const action = booking.whatsapp
                ? `<a data-key="${escapeHtml(key)}" href="https://wa.me/${encodeURIComponent(booking.whatsapp)}?text=${encodeURIComponent(text)}" target="_blank" rel="noopener"
                     style="padding:7px 12px; border-radius:10px; text-decoration:none; font-size:12px; font-weight:600; ${done ? "border:1px solid var(--border); color:var(--text-muted);" : "border:1px solid #1f9d55; color:#1f9d55;"}">${done ? "✓ Avisado" : "Recordar"}</a>`
                : '<span style="font-size:11px; color:var(--text-muted);">Sin celular</span>';
              return `
                <div style="display:flex; gap:10px; align-items:center; padding:8px 0; border-top:1px solid var(--border); margin-top:8px;">
                  ${avatar(booking.name, 32)}
                  <span style="flex:1; min-width:0; font-size:14px; font-weight:600;">${escapeHtml(booking.name)}</span>
                  ${action}
                </div>`;
            }).join("")}
          </section>`).join("") : `<p style="font-size:13px; color:var(--text-muted);">${day.label === "Hoy" ? "No quedan clases con anotados hoy." : "Mañana todavía no hay anotados."}</p>`}`).join("")}`;

    root().querySelectorAll("a[data-key]").forEach((link) => link.addEventListener("click", () => {
      sent[link.dataset.key] = true;
      try { localStorage.setItem(SENT_KEY, JSON.stringify(sent)); } catch (_error) { /* sin almacenamiento: no se recuerda */ }
      setTimeout(() => render(days, gym, offers, today), 300);
    }));
  }

  /** Clases con demanda que tienen lugar libre, con las alumnas a las que más les sirve (suelen venir o tienen clases por usar). */
  function renderOffers(offers, today) {
    if (!offers.length) return "";
    const dayName = (iso) => (iso.slice(0, 10) === today ? "Hoy" : "Mañana");
    return `
      <h3 style="font-size:16px; margin:18px 0 4px;">Lugares libres para ofrecer</h3>
      <p style="font-size:12px; color:var(--text-muted); margin-bottom:10px;">
        Clases casi llenas con algún lugar libre. Ofrecéselo por WhatsApp a quien más le sirve: suele venir a ese horario o tiene clases por usar.
      </p>
      ${offers.map((offer) => `
        <section style="border:1px solid #f3c77a; background:#fffaf0; border-radius:12px; padding:10px 14px; margin-bottom:10px;">
          <div style="font-weight:700;">${dayName(offer.starts_at)} ${escapeHtml(offer.starts_at.slice(11, 16))} · ${escapeHtml(offer.class_type)}${offer.branch_name ? ` · ${escapeHtml(offer.branch_name)}` : ""}
            <span style="font-weight:600; color:#b26a00; margin-left:6px;">${offer.free === 1 ? "1 lugar libre" : `${Number(offer.free)} lugares libres`}</span></div>
          ${offer.candidates.length ? offer.candidates.map((candidate) => {
            const key = `${today}:offer:${offer.session_id}:${candidate.member_id}`;
            const done = Boolean(sent[key]);
            const why = [candidate.usual ? `Suele venir a este horario` : "", candidate.classes_left === null ? "Abono libre" : `Le quedan ${Number(candidate.classes_left)}`].filter(Boolean).join(" · ");
            const action = candidate.whatsapp
              ? `<a data-key="${escapeHtml(key)}" href="https://wa.me/${encodeURIComponent(candidate.whatsapp)}?text=${encodeURIComponent(candidate.message)}" target="_blank" rel="noopener"
                   style="padding:7px 12px; border-radius:10px; text-decoration:none; font-size:12px; font-weight:600; ${done ? "border:1px solid var(--border); color:var(--text-muted);" : "border:1px solid #1f9d55; color:#1f9d55;"}">${done ? "✓ Ofrecido" : "Ofrecer"}</a>`
              : '<span style="font-size:11px; color:var(--text-muted);">Sin celular</span>';
            return `
              <div style="display:flex; gap:10px; align-items:center; padding:8px 0; border-top:1px solid #f3dfb5; margin-top:8px;">
                ${avatar(candidate.name, 32)}
                <span style="flex:1; min-width:0;"><span style="font-size:14px; font-weight:600;">${escapeHtml(candidate.name)}</span>
                  <span style="display:block; font-size:12px; color:var(--text-muted);">${escapeHtml(why)}</span></span>
                ${action}
              </div>`;
          }).join("") : '<p style="font-size:13px; color:var(--text-muted); margin-top:6px;">Nadie más puede tomar este lugar ahora (sin clases disponibles o ya anotados).</p>'}
        </section>`).join("")}`;
  }

  return { loadAdminReminders };
}
