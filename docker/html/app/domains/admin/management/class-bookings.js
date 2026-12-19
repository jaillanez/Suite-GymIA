import { escapeHtml } from "../../../core/security/html.js";
import { isStaffUser, staffBranchId } from "../../../core/auth/current-user.js";
import { renderMorningSummary } from "./morning-summary.js";
import { newIdempotencyKey } from "./membership-types.js";
import { fillColor, seatDots } from "./visual.js";

const INPUT = "padding:9px 10px; background:var(--bg3); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:8px 12px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:12px;";
const LABEL = "display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;";
const MAX_RESULTS = 8;

const normalize = (value) => String(value ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const fullName = (user) => `${user.name || ""} ${user.last_name || ""}`.trim();

/** Suma días a una fecha aaaa-mm-dd sin corrimiento de zona horaria. */
function addDays(iso, days) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

const WEEKDAYS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];

/** Lunes de la semana de una fecha aaaa-mm-dd. */
function weekStart(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return addDays(iso, -((weekday + 6) % 7));
}

/** Texto plano (para alert/textContent) con los alumnos que quedaron sin turno y hay que avisar. */
export function describeAffected({ affected = [], credits_refunded: refunded = 0 }) {
  if (!affected.length) return "No había alumnos anotados.";
  const people = new Map();
  affected.forEach((item) => people.set(item.member_id ?? item.name, item.phone ? `${item.name} (${item.phone})` : item.name));
  return `${refunded === 1 ? "Se devolvió 1 clase" : `Se devolvieron ${refunded} clases`}. Avisales a: ${[...people.values()].join(", ")}.`;
}

/** Minutos que se considera «en curso» una clase que ya empezó (no hay duración cargada). */
const IN_PROGRESS_MINUTES = 60;

/** "aaaa-mm-ddThh:mm" (hora local del gimnasio) a Date local, sin pasar por UTC. */
function localDate(naive) {
  const [date, time = "00:00"] = naive.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  return new Date(y, m - 1, d, hh, mm);
}

/**
 * La clase que conviene tener abierta al entrar hoy: la que está en curso (empezó hace menos de una hora)
 * o, si no, la próxima del día. Otros días no se abre ninguna sola.
 */
export function defaultOpenSession(list, isToday, now = new Date()) {
  if (!isToday || !list.length) return null;
  const sorted = [...list].sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const running = sorted.filter((s) => {
    const start = localDate(s.starts_at);
    return start <= now && now - start < IN_PROGRESS_MINUTES * 60000;
  }).pop();
  return (running || sorted.find((s) => localDate(s.starts_at) > now))?.id ?? null;
}

/**
 * Sección "Turnos" del admin: el día compacto (una línea por clase) y, al tocar una clase, sus anotados
 * para tomar asistencia, anotar y anular. Hoy se abre sola la clase en curso o la próxima.
 * @param {{ apiCall: Function }} deps
 */
export function createClassBookingsHandlers({ apiCall }) {
  let day = null; // aaaa-mm-dd; null = hoy según el servidor
  let today = null;
  let branchId = "";
  let branches = [];
  let members = [];
  let sessions = [];
  let dialog = null;
  let requestId = 0;
  let openIds = new Set();
  let autoOpenFor = null; // día y sucursal para los que ya se abrió la clase próxima

  const visibleSessions = () => sessions.filter((s) => !branchId || !s.branch_id || String(s.branch_id) === branchId);

  /** Al cambiar de día o de sucursal se arranca de cero y se abre sola la clase en curso o la próxima. */
  function applyDefaultOpen() {
    const key = `${day}|${branchId}`;
    if (autoOpenFor === key) return;
    autoOpenFor = key;
    const id = defaultOpenSession(visibleSessions(), day === today);
    openIds = new Set(id ? [id] : []);
  }

  const root = () => document.getElementById("admin-bookings");

  async function loadAdminBookings() {
    if (!root()) return;
    root().innerHTML = '<div class="loading">Cargando turnos...</div>';
    const [usersResponse, branchesResponse] = await Promise.all([apiCall("/admin/users"), apiCall("/v1/admin/branches")]);
    members = (usersResponse?.users || []).filter((user) => user.role === "cliente");
    // Recepción de una sucursal ya recibe solo sus clases: no hay sucursal para elegir.
    branches = staffBranchId() ? [] : (branchesResponse?.branches || []).filter((branch) => branch.is_active !== false);
    if (!branches.some((branch) => String(branch.id) === branchId)) branchId = "";
    autoOpenFor = null; // al volver a la sección, se abre de nuevo la clase en curso o la próxima
    // Recepción no tiene «Resumen»: el «Buen día» le aparece arriba de Turnos.
    if (isStaffUser()) renderMorningSummary(document.getElementById("morning-summary-staff"), { apiCall });
    await loadDay();
  }

  async function loadDay(message) {
    const current = ++requestId;
    const response = await apiCall(`/v1/admin/class-sessions${day ? `?date=${encodeURIComponent(day)}` : ""}`);
    if (current !== requestId) return; // se eligió otro día mientras cargaba
    if (!response?.sessions) {
      root().innerHTML = `<p style="color:var(--danger);">${escapeHtml(response?.error || "No se pudieron cargar los turnos.")}</p>`;
      return;
    }
    ({ sessions, today } = response);
    day = response.date;
    applyDefaultOpen();
    render(message);
  }

  function render(message) {
    const visible = visibleSessions();
    const [y, m, d] = day.split("-").map(Number);
    const title = new Date(y, m - 1, d).toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long" });
    const monday = weekStart(day);
    const strip = Array.from({ length: 7 }, (_, i) => {
      const iso = addDays(monday, i);
      const [, , dd] = iso.split("-").map(Number);
      const [yy, mm] = iso.split("-").map(Number);
      const weekday = WEEKDAYS[new Date(Date.UTC(yy, mm - 1, dd)).getUTCDay()];
      const selected = iso === day;
      return `<button type="button" data-day="${iso}" aria-pressed="${selected}" aria-label="${weekday} ${dd}${iso === today ? " (hoy)" : ""}"
        style="flex:1; min-width:40px; padding:8px 2px; border-radius:12px; cursor:pointer; font:inherit; line-height:1.2;
        border:1px solid ${selected ? "var(--teal)" : "var(--border)"}; background:${selected ? "var(--teal)" : "var(--card)"}; color:${selected ? "#fff" : "var(--text)"};">
        <span style="display:block; font-size:11px; opacity:0.8;">${weekday}</span>
        <span style="display:block; font-size:17px; font-weight:700;">${dd}</span>
        ${iso === today ? `<span style="display:block; width:5px; height:5px; border-radius:50%; margin:2px auto 0; background:${selected ? "#fff" : "var(--orange)"};"></span>` : ""}
      </button>`;
    }).join("");
    root().innerHTML = `
      <div style="display:flex; gap:6px; align-items:stretch; margin-bottom:12px;">
        <button type="button" data-day="${addDays(day, -7)}" aria-label="Semana anterior" style="${BTN_SECONDARY}">◀</button>
        <div style="display:flex; gap:6px; flex:1; min-width:0; overflow-x:auto;">${strip}</div>
        <button type="button" data-day="${addDays(day, 7)}" aria-label="Semana siguiente" style="${BTN_SECONDARY}">▶</button>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end; margin-bottom:14px;">
        <div>
          <label for="bookings-day" style="${LABEL}">Ir a una fecha</label>
          <input id="bookings-day" type="date" value="${day}" style="${INPUT}">
        </div>
        ${day === today ? "" : `<button type="button" data-day="${today}" style="${BTN_SECONDARY}">Hoy</button>`}
        ${branches.length ? `
          <div>
            <label for="bookings-branch" style="${LABEL}">Sucursal</label>
            <select id="bookings-branch" style="${INPUT}">
              <option value="">Todas</option>
              ${branches.map((b) => `<option value="${b.id}" ${String(b.id) === branchId ? "selected" : ""}>${escapeHtml(b.name)}</option>`).join("")}
            </select>
          </div>` : ""}
      </div>
      <h4 style="font-size:15px; margin-bottom:8px;">${escapeHtml(title[0].toUpperCase() + title.slice(1))}${day === today ? " (hoy)" : ""}</h4>
      <div data-role="message" role="status" aria-live="polite" style="font-size:13px; margin-bottom:10px;"></div>
      <div style="display:grid; gap:10px;">
        ${visible.length ? visible.map(renderSession).join("") : '<p style="color:var(--text-muted); font-size:13px;">No hay clases este día.</p>'}
      </div>`;
    bind();
    if (message) showMessage(message.text, message.ok);
  }

  function renderSession(session) {
    const booked = session.bookings.length;
    const free = Math.max(session.capacity - booked, 0);
    // La sala suele llamarse como la sucursal: no repetirla.
    const room = session.room && session.room !== session.branch_name ? session.room : null;
    const details = [session.instructor, room, session.branch_name && `📍 ${session.branch_name}`].filter(Boolean).join(" · ");
    const canBook = day >= today;
    const open = openIds.has(session.id);
    const color = fillColor(booked, session.capacity);
    const waiting = session.waitlist.length;
    const marked = session.started ? session.bookings.filter((b) => b.attended !== null && b.attended !== undefined).length : 0;
    const status = [
      free ? `${free} ${free === 1 ? "libre" : "libres"}` : "Completa",
      waiting && `${waiting} en espera`,
      session.started && booked && `asistencia ${marked}/${booked}`,
    ].filter(Boolean).join(" · ");
    return `
      <section data-session="${session.id}" style="min-width:0; overflow:hidden; border:1px solid ${open ? "var(--teal)" : "var(--border)"}; border-left:5px solid ${color}; border-radius:12px; background:var(--card); ${session.started && !open ? "opacity:0.75;" : ""}">
        <button type="button" data-action="toggle" aria-expanded="${open}" aria-controls="session-body-${session.id}"
          style="all:unset; box-sizing:border-box; width:100%; cursor:pointer; padding:12px; display:flex; gap:10px; align-items:center;">
          <span style="font-weight:800; font-size:17px; flex:none;">${escapeHtml(session.starts_at.slice(11, 16))}</span>
          <span style="flex:1; min-width:0;">
            <span style="display:block; font-weight:700; font-size:15px;">${escapeHtml(session.class_type)}</span>
            <span style="display:block; font-size:12px; color:var(--text-muted); margin:2px 0 6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(details)}</span>
            ${seatDots(booked, session.capacity)}
          </span>
          <span style="text-align:right; flex:none; max-width:96px;">
            <span style="display:block; font-weight:800; font-size:16px; color:${color};">${booked}/${session.capacity}</span>
            <span style="display:block; font-size:11px; color:var(--text-muted);">${escapeHtml(status)}</span>
          </span>
          <span aria-hidden="true" style="flex:none; font-size:14px; color:var(--text-muted); transform:rotate(${open ? 90 : 0}deg); transition:transform .15s;">›</span>
        </button>
        ${open ? `
          <div id="session-body-${session.id}" style="padding:0 14px 14px;">
            <div style="display:flex; flex-wrap:wrap; gap:8px; justify-content:flex-end;">
              ${canBook ? `<button type="button" data-action="open-book" style="${BTN_SECONDARY}">+ Anotar alumno</button>` : ""}
              ${session.started ? "" : `<button type="button" data-action="suspend" style="${BTN_SECONDARY} color:var(--danger);">Suspender clase</button>`}
            </div>
            <div data-role="picker"></div>
            ${renderPeople(session.bookings, session.started) || '<p style="font-size:13px; color:var(--text-muted); margin-top:10px;">Sin anotados.</p>'}
            ${waiting ? `<div style="font-size:12px; font-weight:700; color:var(--orange); margin-top:12px;">Lista de espera</div>${renderPeople(session.waitlist)}` : ""}
          </div>` : ""}
      </section>`;
  }

  function attendanceButtons(booking) {
    const option = (value, label, color) => {
      const on = booking.attended === value;
      return `<button type="button" data-action="attendance" data-value="${value}" data-kind="${booking.kind}" data-id="${booking.id}" aria-pressed="${on}"
        aria-label="${escapeHtml(booking.name)}: ${label}" style="${BTN_SECONDARY} ${on ? `background:${color}; border-color:${color}; color:#fff; font-weight:700;` : ""}">${label}</button>`;
    };
    return option(true, "✓ Vino", "var(--teal)") + option(false, "✗ Faltó", "#c0392b");
  }

  function renderPeople(list, started = false) {
    return list.map((booking) => {
      const left = !booking.member_id ? "" : booking.unlimited ? "Abono libre" : `Le quedan ${booking.classes_left}`;
      return `
        <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between; padding:8px 0; border-top:1px solid var(--border); margin-top:8px;">
          <div style="min-width:0;">
            <span style="font-size:14px; font-weight:600;">${escapeHtml(booking.name)}</span>
            <span style="font-size:12px; color:var(--text-muted); margin-left:8px;">${escapeHtml([booking.phone, left].filter(Boolean).join(" · "))}</span>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            ${started ? attendanceButtons(booking) : ""}
            <button type="button" data-action="cancel" data-kind="${booking.kind}" data-id="${booking.id}" aria-label="Anular turno de ${escapeHtml(booking.name)}" style="${BTN_SECONDARY}">Anular</button>
          </div>
        </div>`;
    }).join("");
  }

  function showMessage(text, ok) {
    const slot = root().querySelector('[data-role="message"]');
    slot.style.color = ok ? "var(--success)" : "var(--danger)";
    slot.textContent = text;
    slot.scrollIntoView({ block: "nearest" });
  }

  function goTo(nextDay) {
    if (!nextDay) return;
    day = nextDay;
    loadDay();
  }

  function bind() {
    root().querySelectorAll("[data-day]").forEach((button) => button.addEventListener("click", () => goTo(button.dataset.day)));
    root().querySelector("#bookings-day").addEventListener("change", (event) => goTo(event.target.value));
    root().querySelector("#bookings-branch")?.addEventListener("change", (event) => {
      branchId = event.target.value;
      applyDefaultOpen();
      render();
    });
    root().querySelectorAll("[data-session]").forEach((card) => {
      const session = sessions.find((s) => s.id === Number(card.dataset.session));
      card.querySelector('[data-action="toggle"]').addEventListener("click", () => {
        if (openIds.has(session.id)) openIds.delete(session.id);
        else openIds.add(session.id);
        render();
        root().querySelector(`[data-session="${session.id}"] [data-action="toggle"]`)?.focus();
      });
      card.querySelector('[data-action="open-book"]')?.addEventListener("click", () => openPicker(card, session));
      card.querySelector('[data-action="suspend"]')?.addEventListener("click", (event) => suspend(event.currentTarget, session));
      card.querySelectorAll('[data-action="attendance"]').forEach((button) => button.addEventListener("click", () => {
        const booking = session.bookings.find((b) => b.kind === button.dataset.kind && b.id === Number(button.dataset.id));
        markAttendance(session, booking, button.dataset.value === "true");
      }));
      card.querySelectorAll('[data-action="cancel"]').forEach((button) => button.addEventListener("click", () => {
        const booking = [...session.bookings, ...session.waitlist]
          .find((b) => b.kind === button.dataset.kind && b.id === Number(button.dataset.id));
        askCancel(session, booking);
      }));
    });
  }

  /** Marca si vino o faltó; tocar de nuevo la opción marcada la deja sin marcar. */
  async function markAttendance(session, booking, value) {
    if (!booking) return;
    const next = booking.attended === value ? null : value;
    const response = await apiCall(
      `/v1/admin/class-sessions/${session.id}/bookings/${booking.kind}/${booking.id}/attendance`,
      { method: "PUT", body: JSON.stringify({ attended: next }) },
    );
    if (!response) return;
    if (response.error) {
      showMessage(response.error, false);
      return;
    }
    booking.attended = response.attended;
    render();
  }

  function openPicker(card, session) {
    const slot = card.querySelector('[data-role="picker"]');
    if (slot.innerHTML) {
      slot.innerHTML = "";
      return;
    }
    slot.innerHTML = `
      <div style="margin-top:12px; padding:12px; background:var(--bg3); border-radius:10px;">
        <label for="picker-${session.id}" style="${LABEL}">Buscar alumno por nombre, DNI o teléfono</label>
        <input id="picker-${session.id}" type="search" autocomplete="off" style="${INPUT} width:100%; background:var(--card);">
        <div data-role="results" style="display:grid; gap:6px; margin-top:8px;"></div>
        <div data-role="picker-error" role="alert" style="color:var(--danger); font-size:13px; margin-top:6px;"></div>
      </div>`;
    const input = slot.querySelector("input");
    const results = slot.querySelector('[data-role="results"]');
    const error = slot.querySelector('[data-role="picker-error"]');
    const booked = new Set([...session.bookings, ...session.waitlist].map((b) => b.member_id));

    input.addEventListener("input", () => {
      error.textContent = "";
      const words = normalize(input.value).split(/\s+/).filter(Boolean);
      if (!words.length) {
        results.innerHTML = "";
        return;
      }
      const found = members.filter((m) => {
        const haystack = normalize(`${fullName(m)} ${m.dni || ""} ${m.phone || ""}`);
        return words.every((word) => haystack.includes(word));
      });
      results.innerHTML = found.length
        ? found.slice(0, MAX_RESULTS).map((m) => `
            <button type="button" data-member="${m.id}" ${booked.has(m.id) ? "disabled" : ""} style="${BTN_SECONDARY} text-align:left; background:var(--card); ${booked.has(m.id) ? "opacity:0.55; cursor:default;" : ""}">
              <strong>${escapeHtml(fullName(m))}</strong>
              <span style="color:var(--text-muted);">${escapeHtml([m.dni && `DNI ${m.dni}`, m.branch_name, booked.has(m.id) && "ya está en esta clase"].filter(Boolean).join(" · "))}</span>
            </button>`).join("")
          + (found.length > MAX_RESULTS ? `<span style="font-size:12px; color:var(--text-muted);">Hay ${found.length - MAX_RESULTS} más: escribí algo más para encontrarlo.</span>` : "")
        : '<span style="font-size:13px; color:var(--text-muted);">No se encontró ningún alumno.</span>';
    });

    results.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-member]");
      if (!button || button.disabled) return;
      const member = members.find((m) => m.id === Number(button.dataset.member));
      results.querySelectorAll("button").forEach((b) => (b.disabled = true));
      const response = await apiCall(`/v1/admin/class-sessions/${session.id}/bookings`, {
        method: "POST",
        body: JSON.stringify({ member_id: member.id }),
        headers: { "Idempotency-Key": newIdempotencyKey() },
      });
      if (!response?.booking) {
        error.textContent = response?.error || "No se pudo anotar al alumno.";
        results.querySelectorAll("button").forEach((b) => (b.disabled = booked.has(Number(b.dataset.member))));
        return;
      }
      await loadDay({
        ok: true,
        text: response.booking.status === "waitlist"
          ? `La clase está completa: ${fullName(member)} quedó en lista de espera.`
          : `${fullName(member)} quedó en la clase.`,
      });
    });
    input.focus();
  }

  function askCancel(session, booking) {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.setAttribute("aria-labelledby", "cancel-booking-title");
      dialog.style.cssText = "margin:auto; width:min(440px, 92vw); padding:20px; border:1px solid var(--border); border-radius:16px; background:var(--card); color:var(--text);";
      document.body.appendChild(dialog);
    }
    const waiting = booking.status === "waitlist";
    const chargeable = !waiting && booking.member_id && booking.uses_class;
    let detail = "El turno no descuenta clases de su abono.";
    if (waiting) detail = "Está en lista de espera: no se le descontó ninguna clase.";
    else if (chargeable) {
      detail = session.refund_by_rule
        ? "Está dentro del plazo para cancelar: por la regla del gimnasio le corresponde la devolución."
        : "Ya pasó el plazo para cancelar: por la regla del gimnasio perdería la clase. La decisión es tuya.";
    }
    dialog.innerHTML = `
      <h3 id="cancel-booking-title" style="font-size:16px; margin-bottom:8px;">Anular turno de ${escapeHtml(booking.name)}</h3>
      <p style="font-size:13px; color:var(--text-muted); margin-bottom:16px;">${escapeHtml(session.starts_at.slice(11, 16))} · ${escapeHtml(session.class_type)}. ${detail}</p>
      <div style="display:grid; gap:8px;">
        ${chargeable
          ? `<button type="button" data-refund="true" style="${BTN_PRIMARY}">Anular y devolver la clase</button>
             <button type="button" data-refund="false" style="${BTN_SECONDARY} color:var(--danger);">Anular sin devolver</button>`
          : `<button type="button" data-refund="false" style="${BTN_PRIMARY}">Anular turno</button>`}
        <button type="button" data-close style="${BTN_SECONDARY}">Volver</button>
      </div>`;
    dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
    dialog.querySelectorAll("[data-refund]").forEach((button) => button.addEventListener("click", async () => {
      dialog.querySelectorAll("button").forEach((b) => (b.disabled = true));
      const wantsRefund = button.dataset.refund === "true";
      const response = await apiCall(
        `/v1/admin/class-sessions/${session.id}/bookings/${booking.kind}/${booking.id}?refund=${wantsRefund}`, { method: "DELETE" });
      dialog.close();
      if (!response?.success) {
        await loadDay({ ok: false, text: response?.error || "No se pudo anular el turno." });
        return;
      }
      let text = `Turno de ${booking.name} anulado.`;
      if (response.credit_refunded) text += " Se le devolvió la clase.";
      else if (wantsRefund) text += " La clase no se pudo devolver: el abono que la pagó ya venció. Si querés dársela igual, sumásela desde Alumnos.";
      if (response.waitlist_promoted) text += " Entró el primero de la lista de espera.";
      await loadDay({ ok: !wantsRefund || response.credit_refunded, text });
    }));
    dialog.showModal();
  }

  async function suspend(button, session) {
    const count = session.bookings.length + session.waitlist.length;
    const effect = count ? `Se ${count === 1 ? "anula 1 turno" : `anulan ${count} turnos`} y se devuelven las clases.` : "No hay alumnos anotados.";
    const scope = session.recurrence_id ? "\nSolo se suspende esta fecha: la clase sigue las otras semanas." : "";
    if (!confirm(`¿Suspender ${session.class_type} de las ${session.starts_at.slice(11, 16)}?\n\n${effect}${scope}`)) return;
    button.disabled = true;
    const response = await apiCall(`/v1/operations/class-sessions/${session.id}?scope=single`, { method: "DELETE" });
    await loadDay(response?.success
      ? { ok: true, text: `Clase suspendida. ${describeAffected(response)}` }
      : { ok: false, text: response?.error || "No se pudo suspender la clase." });
  }

  return { loadAdminBookings };
}
