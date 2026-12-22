import { apiCall, apiPublicCall } from "../../../infrastructure/http/api-client.js";
import { BRAND, applyBrand } from "../../../core/brand.js";
import { clearSession, getToken } from "../../../core/auth/session.js";
import { cancelBookingQuestion } from "../../../core/bookings/cancel-question.js";
import { setupInstallableApp } from "../../../infrastructure/pwa/installable-app.js";
import { disablePushForAccount, enablePush, pushEnabled, pushSupport } from "../../../infrastructure/pwa/push-notifications.js";
import { dismissPasskeyCard, forgetPasskey, hasPasskeyHere, passkeyAvailableHere, passkeyCardDismissed, passkeyIdsHere, registerPasskey } from "../../../infrastructure/auth/passkeys.js";
import { renewSessionIfNeeded } from "../../../infrastructure/http/session-renewal.js";
import { dismissFirstVisit, firstVisitDismissed, renderFirstVisit } from "./first-visit.js";
import { baselineDismissed, dismissBaseline, markMilestoneSeen, renderProgress, unseenMilestone } from "./progress.js";

/** @typedef {import('../../../core/contracts/types.js').GymSettings} GymSettings */

let selectedClass = null;
let classesData = null;
let currentUser = null;
let currentSubdomain = "fitcenter";
let selectedDate = "";
let selectedClassType = "all";
let selectedBranchId = "";
/** Días que la alumna abrió en la lista (se mantienen al refrescar después de reservar). */
const openDays = new Set();
let openDaysTouched = false;
let activeSupportConversationId = null;
let supportPollTimer = null;
let supportPollInFlight = false;
let supportRenderedMessageIds = new Set();
let chatEnterAbortController = null;

const SUPPORT_POLL_INTERVAL_MS = 4000;

const PENDING_BOOKING_KEY = "gymia_pending_booking";

function renderClasses() {
  const container = document.getElementById("classes-container");
  const todayIso = getTodayIsoLocal();
  const hasTypeFilter = selectedClassType !== "all";

  let html = "";
  let firstDay = true;
  (classesData?.classes || []).forEach((dayData) => {
    // New API shape: [{ date: 'YYYY-MM-DD', classes: [...] }]
    const dateIso = String(dayData?.date || "");
    if (selectedDate && dateIso !== selectedDate) {
      return;
    }

    const filteredClasses = (dayData?.classes || []).filter((classItem) => {
      if (selectedBranchId && classItem.branch_id && String(classItem.branch_id) !== selectedBranchId) {
        return false;
      }
      if (!hasTypeFilter) {
        return true;
      }
      return normalizeClassType(classItem.type) === selectedClassType;
    });

    if (!filteredClasses.length) {
      return;
    }

    const headerLabel = formatClassesHeaderLabel(dateIso);
    const isToday = Boolean(dateIso) && dateIso === todayIso;

    // Cada día plegado: fecha, horario y lugares libres; al tocarlo se ven las clases.
    const free = filteredClasses.reduce((sum, item) => sum + Math.max(Number(item.available) || 0, 0), 0);
    const hours = filteredClasses.length > 1
      ? `${filteredClasses[0].time} a ${filteredClasses[filteredClasses.length - 1].time}`
      : filteredClasses[0].time;
    const open = selectedDate ? true : openDaysTouched ? openDays.has(dateIso) : firstDay;
    if (open && !openDaysTouched) openDays.add(dateIso);
    firstDay = false;
    html += `
      <details class="day-card" data-day="${escapeHtml(dateIso)}" ${open ? "open" : ""}>
        <summary class="day-header" style="${isToday ? "background:var(--secondary)" : ""}">
          <span class="day-title">${escapeHtml(headerLabel)}${isToday ? " (Hoy)" : ""}
            <small>${filteredClasses.length === 1 ? "1 clase" : `${filteredClasses.length} clases`} · ${escapeHtml(hours)}</small></span>
          <span class="day-free${free ? "" : " full"}">${free ? `${free} ${free === 1 ? "libre" : "libres"}` : "Completo"}</span>
          <span class="day-chevron" aria-hidden="true">›</span>
        </summary>
        ${filteredClasses.map((classItem) => renderClassItem(classItem, dateIso)).join("")}
      </details>
    `;
  });

  if (classesData?.branch_missing) {
    html = `<p style="text-align:center; padding:16px; margin-bottom:12px; border:1px solid var(--border); border-radius:10px;">Todavía no tenés sucursal asignada. Pedísela al gimnasio para ver y reservar sus clases.</p>${html}`;
  }

  container.innerHTML =
    html || "<p style='text-align:center; color:var(--text-muted); padding:40px;'>No hay clases para los filtros seleccionados</p>";
  container.querySelectorAll("details.day-card").forEach((day) => day.addEventListener("toggle", () => {
    if (selectedDate) return;
    if (!openDaysTouched) {
      openDaysTouched = true;
    }
    if (day.open) openDays.add(day.dataset.day);
    else openDays.delete(day.dataset.day);
  }));
  renderNextClasses();
}

/** Aviso de cupo: urgencia cuando quedan pocos lugares. Devuelve [texto, clase css]. */
function spotsLabel(available, spots) {
  if (available <= 0) return ["Completa · podés anotarte en lista de espera", "full"];
  if (available === 1) return ["¡Último lugar!", "low"];
  if (available <= 3) return [`Quedan ${available} lugares`, "low"];
  return [`${available} de ${spots} libres`, "available"];
}

function seatBar(available, spots) {
  if (!spots || spots > 20) return "";
  const taken = Math.max(spots - available, 0);
  const color = available <= 0 ? "#2f3b3c" : available <= 3 ? "var(--secondary)" : "var(--primary)";
  return `<div class="seat-bar" aria-hidden="true">${Array.from({ length: spots }, (_, i) =>
    `<span style="background:${i < taken ? color : "rgba(0,0,0,0.09)"}"></span>`).join("")}</div>`;
}

/** Las especialidades del profe de la clase (hasta 3), para que la alumna elija con quién ir. */
function specialtyChips(specialties) {
  const list = (Array.isArray(specialties) ? specialties : []).slice(0, 3);
  return list.length ? `<div class="spec-chips">${list.map((s) => `<span class="spec-chip">${escapeHtml(s)}</span>`).join("")}</div>` : "";
}

/** En la lista de clases, las especialidades van en un solo renglón para no alargar cada clase. */
function specialtyLine(specialties) {
  const list = Array.isArray(specialties) ? specialties.filter(Boolean) : [];
  return list.length ? `<div class="spec-line">${escapeHtml(list.join(" · "))}</div>` : "";
}

function renderClassItem(classItem, dateIso) {
  const [label, tone] = spotsLabel(classItem.available, classItem.spots);
  const details = [classItem.instructor, classItem.duration ? `${classItem.duration} min` : null,
    classItem.branch_name ? `📍 ${classItem.branch_name}` : null].filter(Boolean).join(" · ");
  return `
    <div class="class-item">
      <div class="class-info">
        <div class="class-time">${escapeHtml(classItem.time)}</div>
        <div class="class-details">
          <h4>${escapeHtml(classItem.type)}</h4>
          <p>${escapeHtml(details)}</p>
          ${specialtyLine(classItem.instructor_specialties)}
          ${seatBar(classItem.available, classItem.spots)}
          <span class="spots ${tone}">${escapeHtml(label)}</span>
        </div>
      </div>
      <button type="button" class="btn-reserve ${classItem.available <= 0 ? "waitlist" : ""}"
        data-type="${escapeHtml(classItem.type)}" data-date="${escapeHtml(dateIso)}" data-time="${escapeHtml(classItem.time)}"
        data-instructor="${escapeHtml(classItem.instructor)}" data-available="${Number(classItem.available) || 0}"
        data-session="${classItem.session_id ? Number(classItem.session_id) : ""}">
        ${classItem.available <= 0 ? "Lista de espera" : "Reservar"}
      </button>
    </div>`;
}

/** Las próximas clases (las que todavía no empezaron) arriba de todo, para reservar en un toque. */
/** Vuelve a traer las clases para que los lugares libres reflejen la reserva recién hecha. */
async function refreshClassesAfterBooking() {
  try {
    classesData = await fetchClasses(currentSubdomain);
    renderClasses();
  } catch (_error) {
    // Si falla, la lista se actualiza la próxima vez que se abra la página.
  }
}

function renderNextClasses() {
  const box = document.getElementById("next-classes");
  if (!box) return;
  const now = new Date();
  const today = getTodayIsoLocal();
  const hhmm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const upcoming = [];
  (classesData?.classes || []).forEach((dayData) => {
    const dateIso = String(dayData?.date || "");
    (dayData?.classes || []).forEach((classItem) => {
      if (dateIso < today || (dateIso === today && classItem.time <= hhmm)) return;
      if (selectedBranchId && classItem.branch_id && String(classItem.branch_id) !== selectedBranchId) return;
      upcoming.push({ dateIso, classItem });
    });
  });
  upcoming.sort((a, b) => `${a.dateIso} ${a.classItem.time}`.localeCompare(`${b.dateIso} ${b.classItem.time}`));
  const next = upcoming.slice(0, 4);
  if (!next.length) {
    box.innerHTML = "";
    return;
  }
  const tomorrow = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return d.toLocaleDateString("en-CA"); })();
  const dayLabel = (iso) => {
    if (iso === today) return "Hoy";
    if (iso === tomorrow) return "Mañana";
    const [y, m, d] = iso.split("-").map(Number);
    const text = new Date(y, m - 1, d).toLocaleDateString("es-AR", { weekday: "long", day: "numeric" });
    return text[0].toUpperCase() + text.slice(1);
  };
  box.innerHTML = `
    <div class="next-title">Próximas clases</div>
    <div class="next-grid">${next.map(({ dateIso, classItem }) => {
      const [label, tone] = spotsLabel(classItem.available, classItem.spots);
      return `
        <button type="button" class="next-card"
          data-type="${escapeHtml(classItem.type)}" data-date="${escapeHtml(dateIso)}" data-time="${escapeHtml(classItem.time)}"
          data-instructor="${escapeHtml(classItem.instructor)}" data-available="${Number(classItem.available) || 0}"
          data-session="${classItem.session_id ? Number(classItem.session_id) : ""}">
          <strong>${escapeHtml(classItem.type)}</strong>
          <span class="when">${escapeHtml(dayLabel(dateIso))} ${escapeHtml(classItem.time)}${classItem.branch_name ? ` · ${escapeHtml(classItem.branch_name)}` : ""}</span>
          ${seatBar(classItem.available, classItem.spots)}
          <span class="spots ${tone}">${escapeHtml(label)}</span>
        </button>`;
    }).join("")}</div>`;
}

function formatMoney(value) {
  return new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS", maximumFractionDigits: 0 }).format(Number(value || 0));
}

function durationText(unit, count) {
  const names = { day: ["día", "días"], week: ["semana", "semanas"], month: ["mes", "meses"] }[unit] || [unit, unit];
  return count === 1 ? names[0] : `${count} ${names[1]}`;
}

/** Detalle del abono sin repetir el nombre ("8 clases" ya lo dice el nombre). */
function planDetail(plan) {
  const credits = plan.class_credits ? `${Number(plan.class_credits)} ${plan.class_credits === 1 ? "clase" : "clases"}` : "Clases libres";
  const parts = [plan.name.toLowerCase().includes(credits.toLowerCase()) ? null : credits, plan.description || null];
  return parts.filter(Boolean).join(" · ");
}

/** Información del estudio debajo de las clases: cómo funciona, abonos y sucursales. */
function renderGymInfo(settings) {
  const box = document.getElementById("gym-info");
  if (!box) return;
  const hours = Number(settings.cancel_without_penalty_hours || 0);
  const perks = [
    ["👀", "Lugares libres a la vista"],
    ["⏳", "Lista de espera automática"],
    ["↩️", hours ? `Cancelás hasta ${hours} h antes sin perder la clase` : "Cancelás desde la app"],
  ];
  const plans = settings.membership_types || [];
  const branches = (settings.branches || []).filter((b) => b.name);
  const instructors = (settings.instructors || []).filter((i) => i.name && (i.specialties?.length || i.bio));
  box.innerHTML = `
    <div class="perks">${perks.map(([icon, text]) => `<div class="perk"><span aria-hidden="true">${icon}</span>${escapeHtml(text)}</div>`).join("")}</div>
    ${plans.length ? `
      <h2 class="info-title">Abonos</h2>
      <div class="plans">${plans.map((plan) => `
        <div class="plan${plan.popular ? " popular" : ""}">
          ${plan.popular ? '<span class="plan-badge">El más elegido</span>' : ""}
          <div class="plan-name">${escapeHtml(plan.name)}</div>
          <div class="plan-price">${escapeHtml(formatMoney(plan.price))}<small> / ${escapeHtml(durationText(plan.duration_unit, plan.duration_count))}</small></div>
          ${planDetail(plan) ? `<div class="plan-detail">${escapeHtml(planDetail(plan))}</div>` : ""}
        </div>`).join("")}</div>` : ""}
    ${instructors.length ? `
      <h2 class="info-title">Nuestros profes</h2>
      <div class="instructors">${instructors.map((teacher) => `
        <div class="instructor">
          <div class="instructor-head">
            <span class="instructor-avatar" aria-hidden="true">${escapeHtml(teacher.name.trim().charAt(0).toUpperCase())}</span>
            <strong>${escapeHtml(teacher.name)}</strong>
          </div>
          ${specialtyChips(teacher.specialties)}
          ${teacher.bio ? `<p>${escapeHtml(teacher.bio)}</p>` : ""}
        </div>`).join("")}</div>` : ""}
    ${branches.length ? `
      <h2 class="info-title">${branches.length > 1 ? "Sucursales" : "Dónde estamos"}</h2>
      <div class="branches">${branches.map((branch) => `
        <a class="branch" target="_blank" rel="noopener" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${branch.address || branch.name} ${settings.gym_name || ""}`)}">
          <strong>${escapeHtml(branch.name)}</strong>
          <span>${escapeHtml(branch.address || "Ver en el mapa")}</span>
        </a>`).join("")}</div>` : ""}`;
}

function normalizeClassType(value) {
  return String(value || "")
    .trim()
    .toLowerCase();
}

function getTodayIsoLocal() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function formatClassesHeaderLabel(dateIso) {
  const parts = String(dateIso || "").split("-").map((value) => Number(value));
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
    return "Clases";
  }

  const [year, month, day] = parts;
  const date = new Date(year, month - 1, day);
  const days = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
  const months = [
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
  ];

  const dayName = days[date.getDay()] || "";
  const monthName = months[month - 1] || "";
  return `${dayName} ${day} de ${monthName}`.trim();
}

function populateClassTypeOptions() {
  const select = document.getElementById("classes-type-filter");
  if (!select) {
    return;
  }

  const typeMap = new Map();
  (classesData?.classes || []).forEach((dayData) => {
    (dayData?.classes || []).forEach((classItem) => {
      const key = normalizeClassType(classItem.type);
      if (!key || typeMap.has(key)) {
        return;
      }
      typeMap.set(key, classItem.type);
    });
  });

  const options = [
    '<option value="all">Todas las clases</option>',
    ...Array.from(typeMap.entries())
      .sort((a, b) => a[1].localeCompare(b[1], "es"))
      .map(([value, label]) => `<option value="${value}">${label}</option>`),
  ];

  select.innerHTML = options.join("");
  select.value = selectedClassType;
}

/** El filtro aparece solo si hay clases de más de una sucursal para elegir. */
function populateBranchOptions() {
  const branches = new Map();
  (classesData?.classes || []).forEach((day) =>
    (day?.classes || []).forEach((item) => item.branch_id && branches.set(String(item.branch_id), item.branch_name)),
  );
  if (!branches.has(selectedBranchId)) selectedBranchId = "";
  const select = document.getElementById("classes-branch-filter");
  select.innerHTML = '<option value="">Todas las sucursales</option>' + Array.from(branches)
    .sort((a, b) => a[1].localeCompare(b[1], "es"))
    .map(([id, name]) => `<option value="${escapeHtml(id)}">${escapeHtml(name)}</option>`)
    .join("");
  select.value = selectedBranchId;
  document.getElementById("classes-branch-control").style.display = branches.size > 1 ? "" : "none";
}

/** Con sesión iniciada el servidor devuelve solo las clases de la sucursal del alumno. */
async function fetchClasses(subdomain) {
  const token = getToken();
  const response = await fetch(`/api/gym/classes?subdomain=${encodeURIComponent(subdomain)}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) throw new Error("classes_unavailable");
  return response.json();
}

function bindClassFilters() {
  const branchSelect = document.getElementById("classes-branch-filter");
  branchSelect?.addEventListener("change", () => {
    selectedBranchId = branchSelect.value;
    renderClasses();
  });
  const dateInput = document.getElementById("classes-date-filter");
  const typeSelect = document.getElementById("classes-type-filter");
  const clearButton = document.getElementById("classes-clear-filters");

  dateInput?.addEventListener("change", () => {
    selectedDate = dateInput.value || "";
    renderClasses();
  });

  typeSelect?.addEventListener("change", () => {
    selectedClassType = typeSelect.value || "all";
    renderClasses();
  });

  clearButton?.addEventListener("click", () => {
    selectedDate = "";
    selectedClassType = "all";
    selectedBranchId = "";
    if (branchSelect) {
      branchSelect.value = "";
    }
    if (dateInput) {
      dateInput.value = "";
    }
    if (typeSelect) {
      typeSelect.value = "all";
    }
    renderClasses();
  });
}

function openModal(type, dateIso, time, instructor, available, sessionId = null) {
  const dateLabel = formatClassesHeaderLabel(dateIso);
  selectedClass = { type, date: dateIso, dayLabel: dateLabel, time, instructor, available, sessionId };
  document.getElementById("modal-class-name").textContent = type;
  document.getElementById("modal-class-info").textContent = `${dateLabel} ${time} - ${instructor}`;

  const hasSession = Boolean(getToken());
  const authRequired = document.getElementById("auth-required");
  const bookingSubmitForm = document.getElementById("booking-submit-form");

  authRequired.style.display = hasSession ? "none" : "block";
  bookingSubmitForm.style.display = hasSession ? "block" : "none";
  document.getElementById("success-message").classList.remove("show");
  document.getElementById("success-extra").innerHTML = "";
  document.getElementById("booking-modal").classList.add("active");

  if (hasSession) {
    hydrateBookingUser();
  }

  document.getElementById("client-phone").value = "";
}

function closeModal() {
  document.getElementById("booking-modal").classList.remove("active");
}

async function submitBooking(event) {
  event.preventDefault();

  const token = getToken();
  if (!token) {
    persistPendingBooking();
    redirectToAuth("login");
    return;
  }

  const user = await ensureCurrentUser();
  if (!user) {
    persistPendingBooking();
    redirectToAuth("login");
    return;
  }

  const payload = {
    session_id: selectedClass.sessionId,
    class_type: selectedClass.type,
    day: selectedClass.date,
    time: selectedClass.time,
    subdomain: currentSubdomain,
    client_name: user?.name || undefined,
    client_phone: document.getElementById("client-phone").value,
  };

  try {
    const response = await fetch("/api/gym/classes/book", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(payload),
    });

    if (response.status === 401) {
      clearSession();
      persistPendingBooking();
      redirectToAuth("login");
      return;
    }

    const result = await response.json();

    if (result.success) {
      document.getElementById("auth-required").style.display = "none";
      document.getElementById("booking-submit-form").style.display = "none";
      document.getElementById("success-details").textContent = result.message;
      renderBookingExtra(result);
      document.getElementById("success-message").classList.add("show");
      // Si ya le avisamos acá que fue su última clase paga, no se repite el aviso arriba de las clases.
      ensureCurrentUser(true).then((fresh) => {
        if (result.last_paid_class && fresh) localStorage.setItem(noClassesKey(fresh), "1");
        return updateSessionPanel();
      }).catch(() => {});
      sessionStorage.removeItem(PENDING_BOOKING_KEY);
      return;
    }

    alert(result.error || "Error al realizar la reserva");
  } catch (_error) {
    alert("Error de conexión");
  }
}

/** Debajo de «¡Reserva confirmada!»: cuántas clases le quedan y, si fue la última paga, que renueve. */
function renderBookingExtra(result) {
  const box = document.getElementById("success-extra");
  if (!box) return;
  if (result.last_paid_class) {
    box.innerHTML = `<div class="last-class-note">
        <strong>Esta fue la última clase paga de tu abono.</strong><br>
        Para seguir reservando, renovalo desde «Mi cuenta».
        <br><button type="button" data-open-account>Ver mi cuenta</button>
      </div>`;
    box.querySelector("[data-open-account]").addEventListener("click", () => {
      closeModal();
      openReservationFeature("cuenta");
    });
    return;
  }
  const left = result.credits_left;
  box.innerHTML = result.booking?.status === "confirmed" && left != null
    ? `<p class="feature-note" style="margin-top:8px;">Te ${left === 1 ? "queda 1 clase" : `quedan ${Number(left)} clases`} en tu abono.</p>`
    : "";
}

function getRedirectTarget() {
  return `${window.location.pathname}${window.location.search}`;
}

function redirectToAuth(mode = "login") {
  const params = new URLSearchParams({ next: getRedirectTarget() });
  if (mode === "register") {
    params.set("mode", "register");
  }
  window.location.href = `/index.html?${params.toString()}`;
}

function persistPendingBooking() {
  if (!selectedClass) {
    return;
  }
  sessionStorage.setItem(PENDING_BOOKING_KEY, JSON.stringify(selectedClass));
}

async function hydrateBookingUser() {
  const user = await ensureCurrentUser();
  if (!user) {
    return;
  }

  document.getElementById("client-name").value = user.name || "";
  document.getElementById("client-email").value = user.email || "";
}

async function ensureCurrentUser(forceReload = false) {
  if (currentUser && !forceReload) {
    return currentUser;
  }

  const token = getToken();
  if (!token) {
    currentUser = null;
    return null;
  }

  const response = await fetch("/api/auth/me", {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!response.ok) {
    if (response.status === 401) {
      clearSession();
    }
    currentUser = null;
    return null;
  }

  currentUser = await response.json();
  return currentUser;
}

async function updateSessionPanel() {
  const user = await ensureCurrentUser(true);
  const avatar = document.getElementById("reservation-user-avatar");
  const name = document.getElementById("reservation-user-name");
  const plan = document.getElementById("reservation-user-plan");
  const credits = document.getElementById("reservation-user-credits");
  const expiry = document.getElementById("reservation-user-expiry");
  const loginButton = document.getElementById("reservation-login-action");
  const logoutButton = document.getElementById("reservation-logout-action");
  const quickMenu = document.getElementById("reservation-quick-menu");
  const contentLayout = document.getElementById("reservation-content-layout");
  const panel = document.getElementById("reservation-feature-panel");

  if (!user) {
    avatar.textContent = "?";
    name.textContent = "Invitado";
    plan.textContent = "Iniciá sesión para reservar";
    if (credits) {
      credits.textContent = "";
    }
    if (expiry) {
      expiry.textContent = "";
    }
    loginButton.style.display = "inline-flex";
    logoutButton.style.display = "none";
    quickMenu.style.display = "none";
    contentLayout?.classList.add("guest-mode");
    panel?.classList.remove("show");
    if (panel) {
      panel.innerHTML = "";
    }
    setQuickMenuActive("");
    renderMemberNudges(null);
    renderClassSuggestion(null);
    return;
  }

  renderMemberNudges(user);
  renderClassSuggestion(user);
  const initials = user.avatar_initials || (user.name || "U").slice(0, 2).toUpperCase();
  avatar.textContent = initials;
  name.textContent = user.name || user.email || "Usuario";
  plan.textContent = user.role === "admin" ? "Administrador" : (user.plan_status === "active" ? "Plan Activo" : "Sin plan");
  const availableCredits = Number(user.class_credits ?? 0);
  const totalCredits = Number(user.class_credits_total ?? availableCredits);
  if (credits) {
    credits.textContent = user.classes_unlimited
      ? "Cantidad de clases  Libre"
      : `Cantidad de clases  ${availableCredits}/${totalCredits}`;
  }
  if (expiry) {
    // "aaaa-mm-dd" con new Date() se interpreta en UTC y en Argentina mostraría el día anterior.
    const until = user.class_credits_until ? user.class_credits_until.split("-").reverse().join("/") : "-";
    expiry.textContent = `Vencimiento  ${until}`;
  }
  loginButton.style.display = "none";
  logoutButton.style.display = "inline-flex";
  quickMenu.style.display = "block";
  contentLayout?.classList.remove("guest-mode");
}

const PUSH_DISMISS_KEY = "gymia_push_card_dismissed";

/**
 * Publicidad de CompraVendeAquí debajo de la próxima clase: un producto al azar que lleva a comprarlo.
 * El link va a CompraVendeAquí, que cuenta el clic; solo se le dice de qué estudio vino, nunca quién es la alumna.
 */
async function renderPartnerPromo() {
  const box = document.getElementById("partner-promo");
  if (!box) return;
  const result = await apiPublicCall("/promo/card").catch(() => null);
  const item = result?.item;
  if (!item) {
    box.innerHTML = "";
    return;
  }
  let link;
  try {
    link = new URL(item.click_url);
  } catch (_error) {
    return;
  }
  if (link.protocol !== "https:") return;
  link.searchParams.set("gym", currentSubdomain || "");
  link.searchParams.set("lugar", "reservas");
  const price = item.price == null ? "" : new Intl.NumberFormat("es-AR", {
    style: "currency", currency: item.currency === "USD" ? "USD" : "ARS", maximumFractionDigits: 0,
  }).format(item.price);
  box.innerHTML = `
    <a class="promo" href="${escapeHtml(link.toString())}" target="_blank" rel="noopener sponsored">
      <img src="${escapeHtml(item.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">
      <div>
        <small>Publicidad · CompraVendeAquí</small>
        <strong>${escapeHtml(item.title)}</strong>
        ${item.description ? `<p>${escapeHtml(item.description)}</p>` : ""}
        ${price ? `<div class="promo-price">${escapeHtml(price)}</div>` : ""}
      </div>
      <span class="promo-go" aria-hidden="true">Ver ›</span>
    </a>`;
}

/** Arriba de todo: la próxima clase según lo que suele reservar, para reservarla en un toque sin buscarla. */
async function renderClassSuggestion(user) {
  const box = document.getElementById("class-suggestion");
  if (!box) return;
  if (!user || user.role !== "cliente") {
    box.innerHTML = "";
    return;
  }
  const result = await apiCall("/me/suggested-class").catch(() => null);
  const item = result?.suggestion;
  if (!item) {
    box.innerHTML = "";
    return;
  }
  const where = [item.instructor && `con ${item.instructor}`, item.branch_name].filter(Boolean).join(" · ");
  box.innerHTML = `
    <div class="suggest">
      <small>✨ Tu próxima clase</small>
      <h4>${escapeHtml(item.class_type)} · ${escapeHtml(item.when)}</h4>
      <p>${escapeHtml(item.reason)}${where ? ` · ${escapeHtml(where)}` : ""}</p>
      ${item.booking_error
        ? `<div class="suggest-note">${escapeHtml(item.booking_error)}</div>
           <div class="suggest-actions"><button type="button" data-suggest="account">Ver mi cuenta</button></div>`
        : `<div class="suggest-actions">
             <button type="button" data-suggest="book">Reservar</button>
             <span style="font-size:13px; opacity:.85;">${item.free === 1 ? "¡Queda 1 lugar!" : `Quedan ${Number(item.free)} lugares`}</span>
           </div>`}
    </div>`;
  box.querySelector('[data-suggest="account"]')?.addEventListener("click", () => openReservationFeature("cuenta"));
  box.querySelector('[data-suggest="book"]')?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = "Reservando...";
    const booking = await apiCall("/gym/classes/book", {
      method: "POST",
      body: JSON.stringify({ session_id: item.session_id, subdomain: currentSubdomain }),
    });
    const card = box.querySelector(".suggest");
    if (!booking?.success) {
      button.disabled = false;
      button.textContent = "Reservar";
      card.insertAdjacentHTML("beforeend", `<div class="suggest-note">${escapeHtml(booking?.error || "No se pudo reservar")}</div>`);
      return;
    }
    const left = booking.last_paid_class
      ? "Esta fue la última clase paga de tu abono: renovalo desde «Mi cuenta»."
      : booking.credits_left != null ? `Te ${booking.credits_left === 1 ? "queda 1 clase" : `quedan ${Number(booking.credits_left)} clases`} en tu abono.` : "";
    card.innerHTML = `
      <small>✓ Reservada</small>
      <h4>${escapeHtml(booking.booking?.status === "waitlist"
        ? `Quedaste en lista de espera para ${item.when}`
        : `¡Listo! Te esperamos ${item.when}`)}</h4>
      ${left ? `<p>${escapeHtml(left)}</p>` : ""}`;
    const fresh = await ensureCurrentUser(true).catch(() => null);
    if (booking.last_paid_class && fresh) localStorage.setItem(noClassesKey(fresh), "1");
    // La sesión, las clases del abono y la sugerencia siguiente se actualizan en un momento.
    setTimeout(() => { updateSessionPanel().catch(() => {}); }, 4000);
    refreshClassesAfterBooking();
  });
}

/** El aviso «ya usaste todas tus clases» se muestra una vez por abono. */
function noClassesKey(user) {
  return `gymia_no_classes_seen:${user.class_credits_until || user.plan_end_date || ""}`;
}

/** Avisos arriba de las clases: clases por usar antes de que venzan y activar las notificaciones. */
const MAX_NUDGES = 3;

function birthdayDismissKey(user) {
  return `gymia_birthday_dismissed_${user.id}`;
}

async function renderMemberNudges(user) {
  const box = document.getElementById("member-nudges");
  if (!box) return;
  if (!user || user.role !== "cliente") {
    box.innerHTML = "";
    return;
  }
  const parts = [];
  if (!user.has_intake && !firstVisitDismissed(user)) {
    parts.push(`
      <div class="nudge first-visit">
        <p><strong>👋 ¿Es tu primera vez?</strong>
        Contestá 5 preguntas y te recomendamos con qué profe empezar, cuántas veces venir y clases con lugar.</p>
        <button type="button" data-nudge="first-visit">Empezar</button>
        <button type="button" class="link" data-nudge="first-visit-dismiss">Ahora no</button>
      </div>`);
  }
  const milestone = unseenMilestone(user);
  if (milestone) {
    parts.push(`
      <div class="nudge celebrate" data-milestone="${Number(milestone)}">
        <p><strong>🎉 ¡Llegaste a ${Number(milestone)} clases!</strong>
        Gracias por ser parte. Cada clase suma: mirá cuánto avanzaste.</p>
        <button type="button" data-nudge="milestone">Ver mis avances</button>
        <button type="button" class="link" data-nudge="milestone-dismiss">¡Gracias!</button>
      </div>`);
  }
  const progressInfo = user.progress || {};
  if (progressInfo.due) {
    parts.push(`
      <div class="nudge">
        <p><strong>📸 Es momento de tu foto de avance</strong>
        Sacala en el mismo lugar que la del antes y contestá 3 preguntas: vas a ver cuánto cambiaste.</p>
        <button type="button" data-nudge="progress">Sacar foto</button>
      </div>`);
  } else if (!progressInfo.checks && (user.has_intake || firstVisitDismissed(user)) && !baselineDismissed(user)) {
    parts.push(`
      <div class="nudge">
        <p><strong>📸 Guardá tu foto del antes</strong>
        En unos meses la comparás y ves cuánto mejoró tu postura. Solo vos la ves.</p>
        <button type="button" data-nudge="progress">Empezar</button>
        <button type="button" class="link" data-nudge="progress-dismiss">Ahora no</button>
      </div>`);
  }
  if (!user.birth_date && localStorage.getItem(birthdayDismissKey(user)) !== "1") {
    parts.push(`
      <div class="nudge">
        <p><strong>🎂 ¿Cuándo es tu cumple?</strong>
        Contanos y el estudio te saluda en tu día.</p>
        <button type="button" data-nudge="birthday">Cargar</button>
        <button type="button" class="link" data-nudge="birthday-dismiss">Ahora no</button>
      </div>`);
  }
  const toUse = user.classes_to_use;
  if (toUse?.urgent) {
    const until = toUse.until.split("-").reverse().slice(0, 2).join("/");
    const deadline = toUse.days_left === 0 ? "hoy" : toUse.days_left === 1 ? "mañana" : `el ${until}`;
    parts.push(`
      <div class="nudge warn">
        <p><strong>Te ${toUse.classes === 1 ? "queda 1 clase" : `quedan ${Number(toUse.classes)} clases`} por usar</strong>
        Tu abono vence ${escapeHtml(deadline)}: reservalas antes así no las perdés.</p>
      </div>`);
  }

  const seenKey = noClassesKey(user);
  if (!user.classes_unlimited && user.plan_status === "active" && Number(user.class_credits ?? 0) <= 0
      && Number(user.class_credits_total ?? 0) > 0 && localStorage.getItem(seenKey) !== "1") {
    parts.push(`
      <div class="nudge warn" data-key="${escapeHtml(seenKey)}">
        <p><strong>Ya usaste todas las clases de tu abono</strong>
        Para seguir reservando, renovalo desde «Mi cuenta».</p>
        <button type="button" data-nudge="account">Ver mi cuenta</button>
        <button type="button" class="link" data-nudge="dismiss-classes">Entendido</button>
      </div>`);
  }

  const support = pushSupport();
  const dismissed = localStorage.getItem(PUSH_DISMISS_KEY) === "1";
  // En iPhone sin la app agregada a inicio no hay avisos; por ahora no se pide instalar nada.
  if (!dismissed && support === "ok" && !(await pushEnabled().catch(() => false))) {
    parts.push(`<div class="nudge">
          <p><strong>🔔 Activá los avisos</strong>
          Te avisamos al celular si se libera un lugar, si entrás desde la lista de espera o si te quedan clases por usar.</p>
          <button type="button" data-nudge="enable">Activar</button>
          <button type="button" class="link" data-nudge="dismiss">Ahora no</button>
        </div>`);
  }
  // Huella: una tarjeta por vez, para no llenar la pantalla de avisos.
  const pushCardShown = parts.some((part) => part.includes('data-nudge="enable"'));
  if (!pushCardShown && !hasPasskeyHere() && !passkeyCardDismissed() && await passkeyAvailableHere()) {
    parts.push(`<div class="nudge">
        <p><strong>👆 Entrá con tu huella</strong>
        La próxima vez entrás con tu huella, tu cara o el patrón del celular, sin escribir usuario ni contraseña.</p>
        <button type="button" data-nudge="passkey">Activar</button>
        <button type="button" class="link" data-nudge="passkey-dismiss">Ahora no</button>
      </div>`);
  }

  // Como mucho 3 tarjetas a la vez, de la más importante a la menos: al descartar una, aparece la siguiente.
  const rank = (html) => {
    const order = ['class="nudge warn"', 'data-nudge="milestone"', 'data-nudge="progress">Sacar', 'data-nudge="first-visit"',
      'data-nudge="birthday"', 'data-nudge="progress-dismiss"', 'data-nudge="enable"', 'data-nudge="passkey"'];
    const index = order.findIndex((marker) => html.includes(marker));
    return index < 0 ? order.length : index;
  };
  box.innerHTML = parts.map((html, i) => ({ html, i })).sort((a, b) => rank(a.html) - rank(b.html) || a.i - b.i)
    .slice(0, MAX_NUDGES).map((item) => item.html).join("");
  box.querySelector('[data-nudge="first-visit"]')?.addEventListener("click", () => openReservationFeature("primera"));
  const seeMilestone = (event) => {
    const card = event.currentTarget.closest(".nudge");
    markMilestoneSeen(user, Number(card.dataset.milestone));
    card.remove();
  };
  box.querySelector('[data-nudge="milestone-dismiss"]')?.addEventListener("click", seeMilestone);
  box.querySelector('[data-nudge="milestone"]')?.addEventListener("click", (event) => {
    seeMilestone(event);
    openReservationFeature("avances");
  });
  box.querySelectorAll('[data-nudge="progress"]').forEach((button) => button.addEventListener("click", () => openReservationFeature("avances")));
  box.querySelector('[data-nudge="progress-dismiss"]')?.addEventListener("click", (event) => {
    dismissBaseline(user);
    event.currentTarget.closest(".nudge")?.remove();
  });
  box.querySelector('[data-nudge="birthday"]')?.addEventListener("click", async () => {
    await openReservationFeature("cuenta");
    const input = document.getElementById("account-birth");
    input?.scrollIntoView({ behavior: "smooth", block: "center" });
    input?.focus();
  });
  box.querySelector('[data-nudge="birthday-dismiss"]')?.addEventListener("click", (event) => {
    localStorage.setItem(birthdayDismissKey(user), "1");
    event.currentTarget.closest(".nudge")?.remove();
  });
  box.querySelector('[data-nudge="first-visit-dismiss"]')?.addEventListener("click", (event) => {
    dismissFirstVisit(user);
    event.currentTarget.closest(".nudge")?.remove();
  });
  box.querySelector('[data-nudge="passkey"]')?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const card = button.closest(".nudge");
    button.disabled = true;
    try {
      const ok = await registerPasskey();
      if (ok) {
        card.innerHTML = "<p><strong>✓ Huella activada</strong>La próxima vez tocá «Ingresar con huella» en la pantalla de ingreso.</p>";
      } else {
        button.disabled = false;
      }
    } catch (error) {
      card.innerHTML = `<p><strong>No se pudo activar</strong>${escapeHtml(error.message)}</p>`;
    }
  });
  box.querySelector('[data-nudge="passkey-dismiss"]')?.addEventListener("click", (event) => {
    dismissPasskeyCard();
    event.currentTarget.closest(".nudge")?.remove();
  });
  box.querySelector('[data-nudge="enable"]')?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = "Activando...";
    const ok = await enablePush().catch(() => false);
    const card = button.closest(".nudge");
    card.innerHTML = ok
      ? "<p><strong>✓ Avisos activados</strong>Te vamos a avisar cuando se libere un lugar.</p>"
      : "<p><strong>No se pudieron activar</strong>Revisá que el navegador tenga permitido mostrar notificaciones para esta página.</p>";
  });
  const seenNoClasses = (event) => {
    const card = event.currentTarget.closest(".nudge");
    localStorage.setItem(card.dataset.key, "1");
    card.remove();
  };
  box.querySelector('[data-nudge="dismiss-classes"]')?.addEventListener("click", seenNoClasses);
  box.querySelector('[data-nudge="account"]')?.addEventListener("click", (event) => {
    seenNoClasses(event);
    openReservationFeature("cuenta");
  });
  box.querySelector('[data-nudge="dismiss"]')?.addEventListener("click", (event) => {
    localStorage.setItem(PUSH_DISMISS_KEY, "1");
    event.currentTarget.closest(".nudge")?.remove();
  });
}

/** Al tocar una notificación: ?clase=<id> abre esa clase para reservar, ?ver=turnos abre «Mis turnos». */
function openLinkedClass() {
  const params = new URLSearchParams(window.location.search);
  const sessionId = Number(params.get("clase"));
  if (!sessionId) return;
  params.delete("clase");
  const rest = params.toString();
  window.history.replaceState(null, "", `${window.location.pathname}${rest ? `?${rest}` : ""}`);
  for (const dayData of classesData?.classes || []) {
    const classItem = (dayData?.classes || []).find((item) => Number(item.session_id) === sessionId);
    if (classItem) {
      openModal(classItem.type, dayData.date, classItem.time, classItem.instructor, Number(classItem.available) || 0, sessionId);
      return;
    }
  }
}

function logoutFromReservations() {
  stopSupportPolling();
  teardownChatEnterListeners();
  activeSupportConversationId = null;
  supportRenderedMessageIds = new Set();
  disablePushForAccount(getToken());
  clearSession();
  currentUser = null;
  const panel = document.getElementById("reservation-feature-panel");
  if (panel) {
    panel.classList.remove("show");
    panel.innerHTML = "";
  }
  document.querySelectorAll(".quick-btn").forEach((button) => button.classList.remove("active"));
  updateSessionPanel();
  closeModal();
  window.setTimeout(() => {
    window.location.reload();
  }, 30);
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function fetchWithToken(endpoint, options = {}) {
  const token = getToken();
  if (!token) {
    return { ok: false, status: 401, payload: { error: "Sin sesión" } };
  }

  const response = await fetch(`/api${endpoint}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch (_error) {
    payload = null;
  }
  return { ok: response.ok, status: response.status, payload };
}

function renderFeaturePanel(contentHtml) {
  const panel = document.getElementById("reservation-feature-panel");
  if (!panel) {
    return;
  }
  panel.innerHTML = contentHtml;
  panel.classList.add("show");
}

function setQuickMenuActive(feature) {
  document.querySelectorAll(".quick-btn").forEach((button) => {
    const isActive = button.dataset.feature === feature;
    button.classList.toggle("active", isActive);
  });
}

function toggleReservationView(view) {
  const classesTitle = document.getElementById("reservation-classes-title");
  const classesFilters = document.getElementById("classes-filters");
  const classesContainer = document.getElementById("classes-container");
  const panel = document.getElementById("reservation-feature-panel");
  const showClasses = view === "clases";

  if (classesTitle) {
    classesTitle.style.display = showClasses ? "block" : "none";
  }
  if (classesContainer) {
    classesContainer.style.display = showClasses ? "block" : "none";
  }
  if (classesFilters) {
    classesFilters.style.display = showClasses ? "grid" : "none";
  }
  ["gym-info", "next-classes", "member-nudges"].forEach((id) => {
    const element = document.getElementById(id);
    if (element) element.style.display = showClasses ? "block" : "none";
  });

  if (showClasses) {
    stopSupportPolling();
    teardownChatEnterListeners();
    panel?.classList.remove("show");
    if (panel) {
      panel.innerHTML = "";
    }
  } else {
    panel?.classList.add("show");
  }
}

function stopSupportPolling() {
  if (supportPollTimer) {
    window.clearInterval(supportPollTimer);
    supportPollTimer = null;
  }
}

function teardownChatEnterListeners() {
  if (chatEnterAbortController) {
    chatEnterAbortController.abort();
    chatEnterAbortController = null;
  }
}

function appendSupportBubble(messagesContainer, text, isUser = false) {
  const bubble = document.createElement("div");
  bubble.className = `chat-bubble${isUser ? " user" : ""}`;
  bubble.textContent = text;
  messagesContainer.appendChild(bubble);
  messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

async function syncSupportMessages(messagesContainer, messageLabel) {
  if (!activeSupportConversationId || supportPollInFlight || !messagesContainer) {
    return;
  }

  supportPollInFlight = true;
  try {
    const result = await fetchWithToken(`/gymia/support/conversations/${activeSupportConversationId}/messages`);
    if (!result.ok) {
      if (result.status === 401) {
        stopSupportPolling();
        activeSupportConversationId = null;
        if (messageLabel) {
          messageLabel.textContent = "Tu sesión expiró. Iniciá sesión nuevamente.";
        }
      }
      return;
    }

    const items = result.payload?.messages || [];
    const user = currentUser || (await ensureCurrentUser());

    items.forEach((item) => {
      const messageId = Number(item.id || 0);
      if (!messageId || supportRenderedMessageIds.has(messageId)) {
        return;
      }
      supportRenderedMessageIds.add(messageId);
      const isUser = user && Number(item.sender_user_id) === Number(user.id);
      appendSupportBubble(messagesContainer, `${item.sender_name}: ${item.message}`, Boolean(isUser));
    });
  } finally {
    supportPollInFlight = false;
  }
}

async function restoreOpenSupportConversation(messagesContainer, messageLabel) {
  const result = await fetchWithToken("/gymia/support/conversations");
  if (!result.ok) {
    return;
  }

  const conversations = result.payload?.conversations || [];
  const openConversation = conversations.find((conversation) => conversation.status === "open") || null;
  if (!openConversation?.id) {
    activeSupportConversationId = null;
    return;
  }

  activeSupportConversationId = openConversation.id;
  if (messageLabel) {
    messageLabel.textContent = "Modo ayuda activo. Tus mensajes van a soporte humano.";
  }
  await syncSupportMessages(messagesContainer, messageLabel);
}

function startSupportPolling(messagesContainer, messageLabel) {
  stopSupportPolling();
  if (!activeSupportConversationId || !messagesContainer) {
    return;
  }

  supportPollTimer = window.setInterval(async () => {
    const liveContainer = document.getElementById("chat-messages");
    if (!liveContainer || !document.body.contains(liveContainer) || !activeSupportConversationId) {
      stopSupportPolling();
      return;
    }
    await syncSupportMessages(liveContainer, messageLabel);
  }, SUPPORT_POLL_INTERVAL_MS);
}

async function renderTurnosFeature() {
  renderFeaturePanel('<h3>Mis turnos</h3><p class="feature-note">Cargando tus reservas...</p>');
  const result = await fetchWithToken("/schedules");
  if (!result.ok) {
    renderFeaturePanel('<h3>Mis turnos</h3><p class="feature-note">No se pudieron cargar tus turnos.</p>');
    return;
  }

  const upcomingSchedules = result.payload?.upcoming_schedules || result.payload?.schedules || [];
  const historySchedules = result.payload?.history_schedules || [];

  const statusMeta = (status) => {
    const normalized = String(status || "").toLowerCase();
    if (normalized === "consumido") {
      return { label: "Consumido", color: "var(--success)", bg: "rgba(34,197,94,0.15)" };
    }
    if (normalized === "waitlist") {
      return { label: "Espera", color: "var(--orange)", bg: "rgba(230,138,0,0.15)" };
    }
    if (normalized === "cancelled") {
      return { label: "Cancelado", color: "var(--danger)", bg: "rgba(255,107,107,0.15)" };
    }
    return { label: "Confirmado", color: "var(--teal)", bg: "rgba(26,95,102,0.15)" };
  };

  const renderList = (schedules) => schedules
    .map((schedule) => {
      const meta = statusMeta(schedule.status);
      return `
        <div class="feature-item" style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
          <div style="min-width:0;">
            <strong>${escapeHtml(schedule.class_type)}</strong>
            <span>${escapeHtml(new Date(schedule.date).toLocaleString("es-AR", { dateStyle: "short", timeStyle: "short", hour12: false }))} · ${escapeHtml(schedule.instructor || "Instructor por definir")} · ${escapeHtml(schedule.room || "Sala")}${schedule.branch_name ? ` · 📍 ${escapeHtml(schedule.branch_name)}` : ""}</span>
          </div>
          <div style="display:flex; align-items:center; gap:8px; flex-shrink:0;">
            <span style="white-space:nowrap; padding:4px 10px; border-radius:20px; font-size:11px; font-weight:700; background:${meta.bg}; color:${meta.color};">${meta.label}</span>
            ${schedule.session_id && schedule.segment === "upcoming"
              ? `<button type="button" data-cancel-session="${escapeHtml(schedule.session_id)}" style="padding:10px 12px; border:1px solid var(--border); border-radius:8px; background:transparent; color:var(--danger); font:inherit; font-size:12px; font-weight:600; cursor:pointer;">Cancelar</button>`
              : ""}
          </div>
        </div>
      `;
    })
    .join("");

  const upcomingBlock = upcomingSchedules.length
    ? renderList(upcomingSchedules)
    : '<p style="color:var(--text-muted);">No tenés turnos reservados por ahora.</p>';

  const historyBlock = historySchedules.length
    ? renderList(historySchedules)
    : '<p style="color:var(--text-muted);">No hay turnos consumidos o pasados en los últimos 180 días.</p>';

  renderFeaturePanel(`
    <h3>Mis turnos</h3>
    <div style="display:grid; gap:12px;">
      <div style="padding:12px; border:1px solid var(--border); border-radius:10px; background:var(--bg3);">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:700; margin-bottom:8px;">Próximos turnos</div>
        <div class="feature-list">${upcomingBlock}</div>
      </div>
      <div style="padding:12px; border:1px solid var(--border); border-radius:10px; background:var(--bg3);">
        <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:700; margin-bottom:8px;">Historial (últimos 180 días)</div>
        <div class="feature-list">${historyBlock}</div>
      </div>
    </div>
  `);

  document.querySelectorAll("[data-cancel-session]").forEach((button) => {
    button.addEventListener("click", async () => {
      const schedule = upcomingSchedules.find((item) => String(item.session_id) === button.dataset.cancelSession);
      if (!confirm(cancelBookingQuestion(schedule))) {
        return;
      }
      button.disabled = true;
      const response = await apiCall(`/v1/operations/class-sessions/${encodeURIComponent(button.dataset.cancelSession)}/book`, { method: "DELETE" });
      if (!response?.success) {
        button.disabled = false;
        alert(response?.error || "No se pudo cancelar el turno.");
        return;
      }
      renderTurnosFeature();
    });
  });
}

async function renderPerfilFeature() {
  const user = await ensureCurrentUser(true);
  if (!user) {
    renderFeaturePanel('<h3>Perfil</h3><p class="feature-note">Iniciá sesión para ver tu perfil.</p>');
    return;
  }

  const formatMemberDate = (dateValue) => {
    if (!dateValue) {
      return "No definido";
    }
    // Sin hora se leería en UTC y mostraría el día anterior.
    const parsed = new Date(/^\d{4}-\d{2}-\d{2}$/.test(dateValue) ? `${dateValue}T00:00:00` : dateValue);
    if (Number.isNaN(parsed.getTime())) {
      return "No definido";
    }
    return parsed.toLocaleDateString("es-AR", { day: "numeric", month: "short", year: "numeric" });
  };

  renderFeaturePanel(`
    <h3>Perfil</h3>
    <form id="reservation-profile-form" style="max-width:560px;">
      <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Nombre</label>
          <input type="text" id="reservation-perfil-nombre" value="${escapeHtml(user.name || "")}" style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Apellido</label>
          <input type="text" id="reservation-perfil-apellido" value="${escapeHtml(user.last_name || "")}" style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
      </div>

      <div style="margin-top:12px;">
        <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Email</label>
        <input type="email" id="reservation-perfil-email" value="${escapeHtml(user.email || "")}" readonly style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text-muted); font-size:14px; outline:none;">
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:12px; margin-top:12px;">
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Peso (kg)</label>
          <input type="number" step="0.1" id="reservation-perfil-peso" value="${escapeHtml(user.current_weight || "")}" placeholder="70.5" style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Peso meta (kg)</label>
          <input type="number" step="0.1" id="reservation-perfil-peso-meta" value="${escapeHtml(user.target_weight || "")}" placeholder="65" style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Altura (m)</label>
          <input type="number" step="0.01" id="reservation-perfil-altura" value="${escapeHtml(user.height || "")}" placeholder="1.75" style="width:100%; padding:12px; background:var(--bg); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
      </div>

      <div id="reservation-perfil-mensaje" class="feature-message" style="margin-top:12px;"></div>
      <button type="submit" class="feature-action" style="margin-top:4px;">💾 Guardar cambios</button>
    </form>

    <div style="margin-top:18px; padding:14px; background:var(--bg); border-radius:12px; max-width:560px; border:1px solid var(--border);">
      <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:600; margin-bottom:10px;">Información de cuenta</div>
      <div style="display:flex; justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">
        <span style="color:var(--text-muted);">Plan</span>
        <span style="font-weight:600;">${escapeHtml(user.plan || "No definido")}</span>
      </div>
      <div style="display:flex; justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">
        <span style="color:var(--text-muted);">Estado</span>
        <span style="font-weight:600; color:${user.plan_status === "active" ? "#4ecdc4" : "#ff6b6b"};">${user.plan_status === "active" ? "✓ Activo" : "⏳ Inactivo"}</span>
      </div>
      <div style="display:flex; justify-content:space-between; padding:8px 0;">
        <span style="color:var(--text-muted);">Miembro desde</span>
        <span style="font-weight:600;">${escapeHtml(formatMemberDate(user.membership_start))}</span>
      </div>
    </div>

    <div style="margin-top:18px; padding:14px; background:var(--bg); border-radius:12px; max-width:560px; border:1px solid var(--border);">
      <div style="font-size:12px; color:var(--text-muted); text-transform:uppercase; font-weight:600; margin-bottom:10px;">Cambiar contraseña</div>
      <form id="reservation-password-form" style="display:grid; gap:10px;">
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Contraseña actual</label>
          <input type="password" id="reservation-password-actual" placeholder="Ingresá tu contraseña actual" style="width:100%; padding:12px; background:var(--bg2); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Nueva contraseña</label>
          <input type="password" id="reservation-password-nueva" placeholder="Mínimo 3 caracteres" style="width:100%; padding:12px; background:var(--bg2); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div>
          <label style="display:block; font-size:12px; margin-bottom:6px; color:var(--text-muted); text-transform:uppercase; font-weight:600;">Repetir nueva contraseña</label>
          <input type="password" id="reservation-password-confirmar" placeholder="Repetí la nueva contraseña" style="width:100%; padding:12px; background:var(--bg2); border:1px solid var(--border); border-radius:8px; color:var(--text); font-size:14px; outline:none;">
        </div>
        <div id="reservation-password-mensaje" class="feature-message"></div>
        <button type="submit" class="feature-action">🔐 Actualizar contraseña</button>
      </form>
    </div>
  `);

  const profileForm = document.getElementById("reservation-profile-form");
  const profileMessage = document.getElementById("reservation-perfil-mensaje");
  const passwordForm = document.getElementById("reservation-password-form");
  const passwordMessage = document.getElementById("reservation-password-mensaje");

  profileForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    profileMessage.textContent = "⏳ Guardando cambios...";

    const payload = {
      name: document.getElementById("reservation-perfil-nombre")?.value || "",
      last_name: document.getElementById("reservation-perfil-apellido")?.value || "",
      current_weight: parseFloat(document.getElementById("reservation-perfil-peso")?.value || "") || null,
      target_weight: parseFloat(document.getElementById("reservation-perfil-peso-meta")?.value || "") || null,
      height: parseFloat(document.getElementById("reservation-perfil-altura")?.value || "") || null,
    };

    const result = await fetchWithToken("/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    });

    if (!result.ok) {
      profileMessage.textContent = result.payload?.error || "✗ No se pudieron guardar los cambios.";
      return;
    }

    profileMessage.textContent = "✓ Cambios guardados correctamente.";
    await ensureCurrentUser(true);
    await updateSessionPanel();
  });

  passwordForm?.addEventListener("submit", async (event) => {
    event.preventDefault();

    const currentPassword = document.getElementById("reservation-password-actual")?.value || "";
    const newPassword = document.getElementById("reservation-password-nueva")?.value || "";
    const confirmPassword = document.getElementById("reservation-password-confirmar")?.value || "";

    passwordMessage.textContent = "⏳ Actualizando contraseña...";

    const result = await fetchWithToken("/profile/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    });

    if (!result.ok) {
      passwordMessage.textContent = result.payload?.error || "✗ No se pudo actualizar la contraseña.";
      return;
    }

    passwordMessage.textContent = result.payload?.message || "✓ Contraseña actualizada correctamente.";
    document.getElementById("reservation-password-actual").value = "";
    document.getElementById("reservation-password-nueva").value = "";
    document.getElementById("reservation-password-confirmar").value = "";
  });
}

async function renderChatFeature() {
  stopSupportPolling();
  teardownChatEnterListeners();
  supportRenderedMessageIds = new Set();

  renderFeaturePanel(`
    <h3>Chat con ${escapeHtml(BRAND.assistantName)}</h3>
    <div id="chat-messages" style="background:var(--bg2); border-radius:12px; padding:20px; min-height:260px; display:flex; flex-direction:column; gap:12px; border:1px solid var(--border);">
      <div class="chat-bubble">👋 ¡Hola! Soy ${escapeHtml(BRAND.assistantName)}, tu asistente. ¿En qué puedo ayudarte hoy?</div>
    </div>
    <div class="chat-quick-actions">
      <button class="chat-chip" data-chat-quick="Ayuda">Ayuda</button>
      <button class="chat-chip" data-chat-quick="Cómo reservar una clase">Cómo reservar</button>
      <button class="chat-chip" data-chat-quick="¿Cómo fortalezco las piernas?">Fortalecer piernas</button>
      <button class="chat-chip" data-chat-quick="¿Qué dieta me recomendás para musculación?">Dieta musculación</button>
      <button class="chat-chip" data-chat-quick="Rutina para glúteos y piernas">Glúteos y piernas</button>
      <button class="chat-chip" data-chat-quick="¿Cómo ganar masa muscular sin lesionarme?">Ganar masa muscular</button>
    </div>
    <form id="reservation-chat-form" class="chat-input-row" style="margin-top:16px;">
      <input class="chat-input" id="gymia-input" type="text" placeholder="Preguntale a ${escapeHtml(BRAND.assistantName)}..." required>
      <button class="chat-send" type="submit">↗</button>
    </form>
    <div id="reservation-chat-message" class="feature-message"></div>
  `);

  const form = document.getElementById("reservation-chat-form");
  const input = document.getElementById("gymia-input");
  const message = document.getElementById("reservation-chat-message");
  const messages = document.getElementById("chat-messages");
  let chatSendInFlight = false;
  chatEnterAbortController = new AbortController();
  const { signal } = chatEnterAbortController;

  const triggerChatSubmit = () => {
    if (!form || chatSendInFlight) {
      return;
    }
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit();
      return;
    }
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  };

  const sendMessage = async (rawText) => {
    const text = (rawText || "").trim();
    if (!text || chatSendInFlight) {
      return;
    }

    chatSendInFlight = true;
    input.value = "";

    try {
      messages.innerHTML += `<div class="chat-bubble user">${escapeHtml(text)}</div>`;
      const loadingBubble = document.createElement("div");
      loadingBubble.className = "chat-bubble";
      loadingBubble.textContent = "⏳ Procesando consulta...";
      messages.appendChild(loadingBubble);
      message.textContent = "";
      messages.scrollTop = messages.scrollHeight;

      if (text.toLowerCase() === "ayuda") {
        loadingBubble.textContent = "Seleccioná con quién querés ayuda:";
        const options = document.createElement("div");
        options.className = "chat-quick-actions";
        options.innerHTML = `
          <button class="chat-chip reservation-help-option" data-help-type="technical">Asistencia técnica</button>
          <button class="chat-chip reservation-help-option" data-help-type="gym">Gimnasio</button>
        `;
        messages.appendChild(options);
        message.textContent = "En modo ayuda la IA no interviene.";
        return;
      }

      if (activeSupportConversationId) {
        const result = await fetchWithToken(`/gymia/support/conversations/${activeSupportConversationId}/messages`, {
          method: "POST",
          body: JSON.stringify({ message: text }),
        });
        if (!result.ok) {
          loadingBubble.textContent = result.payload?.error || "❌ No se pudo enviar el mensaje de ayuda.";
          return;
        }
        const sentMessageId = Number(result.payload?.message?.id || 0);
        if (sentMessageId) {
          supportRenderedMessageIds.add(sentMessageId);
        }
        loadingBubble.textContent = "✅ Mensaje enviado a soporte.";
        message.textContent = "";
        await syncSupportMessages(messages, message);
        return;
      }

      const result = await fetchWithToken("/gymia/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });

      if (!result.ok) {
        loadingBubble.textContent = result.payload?.error || "❌ No se pudo procesar la consulta.";
        message.textContent = "";
        return;
      }

      loadingBubble.textContent = result.payload?.response || "No pude generar una respuesta.";
      message.textContent = "";
      messages.scrollTop = messages.scrollHeight;
    } finally {
      chatSendInFlight = false;
    }
  };

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    await sendMessage(input?.value || "");
  }, { signal });

  const onEnterKey = (event) => {
    if (!input || event.isComposing || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }

    const key = String(event.key || "");
    const code = String(event.code || "");
    const keyCode = Number(event.keyCode || 0);
    const isEnter = key === "Enter" || key === "NumpadEnter" || key === "Return" || code === "Enter" || code === "NumpadEnter" || keyCode === 13;
    if (!isEnter) {
      return;
    }

    if (document.activeElement !== input) {
      return;
    }

    event.preventDefault();
    event.stopPropagation();
    triggerChatSubmit();
  };

  input?.addEventListener("keydown", onEnterKey, { signal });
  input?.addEventListener("keyup", onEnterKey, { signal });
  document.addEventListener("keydown", onEnterKey, { capture: true, signal });

  document.querySelectorAll(".chat-chip[data-chat-quick]").forEach((chip) => {
    chip.addEventListener("click", async () => {
      await sendMessage(chip.dataset.chatQuick || "");
    });
  });

  messages?.addEventListener("click", async (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) {
      return;
    }
    const helpButton = target.closest(".reservation-help-option");
    if (!helpButton) {
      return;
    }

    const helpType = helpButton.dataset.helpType;
    const result = await fetchWithToken("/gymia/support/conversations", {
      method: "POST",
      body: JSON.stringify({ help_type: helpType }),
    });
    if (!result.ok) {
      message.textContent = result.payload?.error || "No se pudo iniciar la ayuda.";
      return;
    }

    activeSupportConversationId = result.payload?.conversation?.id || null;
    supportRenderedMessageIds = new Set();
    message.textContent = helpType === "technical"
      ? "Asistencia técnica iniciada. Te responderá un desarrollador."
      : "Ayuda del gimnasio iniciada. Te responderá un administrador.";
    messages.innerHTML += `<div class="chat-bubble">${message.textContent}</div>`;
    await syncSupportMessages(messages, message);
    startSupportPolling(messages, message);
  });

  await restoreOpenSupportConversation(messages, message);
  startSupportPolling(messages, message);
}

const PAYMENT_METHODS = { efectivo: "Efectivo", billetera: "Billetera virtual", banco: "Transferencia" };

function shortDate(iso) {
  return iso ? iso.split("-").reverse().join("/") : "-";
}

/** «Ingreso con huella» dentro de «Mi cuenta»: activarla en este celular y ver o quitar los dispositivos. */
async function renderPasskeySection() {
  const box = document.getElementById("account-passkeys");
  if (!box) return;
  const [list, availableHere] = await Promise.all([
    apiCall("/auth/passkeys").catch(() => null),
    passkeyAvailableHere(),
  ]);
  const passkeys = list?.passkeys || [];
  const here = new Set(passkeyIdsHere());
  // Si el servidor ya no tiene una llave que este celular recordaba, se olvida.
  here.forEach((id) => { if (!passkeys.some((p) => p.credential_id === id)) forgetPasskey(id); });
  const activeHere = passkeys.some((p) => here.has(p.credential_id));
  if (!passkeys.length && !availableHere) {
    box.innerHTML = "";
    return;
  }
  box.innerHTML = `
    <div class="account-section"><h4>Ingreso con huella</h4>
      <p class="feature-note">Entrá con tu huella, tu cara o el patrón del celular, sin escribir usuario ni contraseña.</p>
      ${passkeys.length ? `<ul class="account-list">${passkeys.map((p) => `
        <li><span>${escapeHtml(p.label)}${here.has(p.credential_id) ? " · este dispositivo" : ""}
          <small style="color:var(--text-muted);"> · activada el ${escapeHtml(p.created_at ? new Date(`${p.created_at}Z`).toLocaleDateString("es-AR") : "-")}</small></span>
          <button type="button" class="btn-filter-clear" data-remove-passkey="${Number(p.id)}" data-credential="${escapeHtml(p.credential_id)}">Quitar</button></li>`).join("")}</ul>` : ""}
      ${availableHere && !activeHere ? '<button type="button" class="btn-submit" id="account-passkey-add" style="margin-top:10px;">👆 Activar en este dispositivo</button>' : ""}
      <p class="feature-note" id="account-passkey-msg" style="margin-top:8px;"></p>
    </div>`;
  const msg = document.getElementById("account-passkey-msg");
  document.getElementById("account-passkey-add")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      if (await registerPasskey()) {
        renderPasskeySection();
        return;
      }
    } catch (error) {
      msg.textContent = error.message;
    }
    button.disabled = false;
  });
  box.querySelectorAll("[data-remove-passkey]").forEach((button) => button.addEventListener("click", async () => {
    if (!confirm("¿Quitar el ingreso con huella de este dispositivo?")) return;
    const result = await apiCall(`/auth/passkeys/${encodeURIComponent(button.dataset.removePasskey)}`, { method: "DELETE" });
    if (result?.success) {
      forgetPasskey(button.dataset.credential);
      renderPasskeySection();
    } else {
      msg.textContent = result?.error || "No se pudo quitar";
    }
  }));
}

/** «Mi cuenta»: abono, clases pagas que quedan, lo que falta pagar, pagos y pedido de renovación. */
async function renderCuentaFeature() {
  renderFeaturePanel('<h3>Mi cuenta</h3><p class="feature-note">Cargando...</p>');
  let account;
  try {
    account = await apiCall("/me/account");
  } catch (_error) {
    renderFeaturePanel('<h3>Mi cuenta</h3><p class="feature-note">No se pudo cargar tu cuenta. Probá de nuevo en un rato.</p>');
    return;
  }
  const { plan, current, upcoming = [], payments = [], plans = [], gym = {} } = account;
  const left = plan.credits_left;
  const noClasses = !plan.unlimited && plan.name && Number(left) <= 0;
  const balance = current?.balance || 0;

  const stats = plan.name ? `
    <div class="account-grid">
      <div class="account-stat"><span>Abono</span><strong style="font-size:18px;">${escapeHtml(plan.name)}</strong>
        <small>${plan.active ? `Vence el ${escapeHtml(shortDate(plan.ends_on))}` : "Vencido"}</small></div>
      <div class="account-stat${noClasses ? " warn" : ""}"><span>Clases pagas que te quedan</span>
        <strong>${plan.unlimited ? "Libre" : `${Number(left)} de ${Number(plan.credits_total)}`}</strong>
        <small>${plan.unlimited ? "Reservá las que quieras" : `Para usar hasta el ${escapeHtml(shortDate(plan.credits_until))}`}</small></div>
      ${current ? `<div class="account-stat${balance > 0 ? " warn" : ""}"><span>Saldo del abono</span>
        <strong>${balance > 0 ? escapeHtml(formatMoney(balance)) : "Al día"}</strong>
        <small>Pagaste ${escapeHtml(formatMoney(current.paid))} de ${escapeHtml(formatMoney(current.price))}</small></div>` : ""}
    </div>` : '<p class="feature-note">Todavía no tenés un abono cargado. Elegí uno abajo y pedilo al estudio.</p>';

  const upcomingHtml = upcoming.length ? `
    <div class="account-section"><h4>Renovación ya cargada</h4><ul class="account-list">${upcoming.map((c) => `
      <li><span>${escapeHtml(c.name)} · desde el ${escapeHtml(shortDate(c.starts_on))}</span>
      <strong>${c.balance > 0 ? `Falta ${escapeHtml(formatMoney(c.balance))}` : "Pagado"}</strong></li>`).join("")}</ul></div>` : "";

  const suggested = plans.find((p) => p.name === plan.name) || plans.find((p) => p.popular) || plans[0];
  const renew = plans.length && gym.whatsapp ? `
    <div class="account-section">
      <h4>${noClasses || !plan.active ? "Renová tu abono" : "Renovar o cambiar de abono"}</h4>
      <p class="feature-note">Elegí el abono y mandale el pedido al estudio por WhatsApp: te responden con el link o los datos para pagar.</p>
      <div class="account-renew">
        <select id="account-plan">${plans.map((p, i) => `
          <option value="${i}"${p === suggested ? " selected" : ""}>${escapeHtml(p.name)} · ${escapeHtml(formatMoney(p.price))}</option>`).join("")}</select>
        <a id="account-renew-link" target="_blank" rel="noopener">Pedir link de pago</a>
      </div>
    </div>` : "";

  const paymentsHtml = `
    <div class="account-section"><h4>Mis pagos</h4>${payments.length ? `<ul class="account-list">${payments.map((p) => `
      <li><span>${escapeHtml(shortDate(p.paid_on))} · ${escapeHtml(p.description || PAYMENT_METHODS[p.method] || p.method)}</span>
      <strong>${escapeHtml(formatMoney(p.amount))}</strong></li>`).join("")}</ul>` : '<p class="feature-note">Todavía no hay pagos registrados.</p>'}</div>`;

  const me = currentUser || {};
  const today = new Date();
  const maxBirth = `${today.getFullYear() - 3}-12-31`;
  const details = `
    <div class="account-section"><h4>Mis datos</h4>
      <p class="feature-note">El estudio los usa para saludarte en tu cumple y escribirte si hace falta.</p>
      <form id="account-details-form" class="account-details" novalidate>
        <div><label for="account-birth">Cumpleaños 🎂</label>
          <input type="date" id="account-birth" autocomplete="bday" max="${maxBirth}" value="${escapeHtml(me.birth_date || "")}"></div>
        <div><label for="account-phone">Celular</label>
          <input type="tel" id="account-phone" autocomplete="tel" inputmode="tel" maxlength="50" placeholder="264 471-4106" value="${escapeHtml(me.phone || "")}"></div>
        <div><button type="submit" class="account-link-btn" style="width:100%;">Guardar</button></div>
      </form>
      <p id="account-details-status" class="account-details-status" role="status" aria-live="polite"></p>
    </div>`;

  const firstVisit = `
    <div class="account-section"><h4>Primera visita</h4>
      <p class="feature-note">${currentUser?.has_intake
        ? "Tus respuestas sobre objetivo, molestias y horarios, y la recomendación de profe y clases."
        : "Contestá 5 preguntas y te recomendamos profe, cuántas veces venir y clases con lugar."}</p>
      <button type="button" class="account-link-btn" id="account-first-visit">${currentUser?.has_intake ? "Ver mi recomendación" : "Empezar"}</button>
    </div>`;
  const progressInfo = currentUser?.progress || {};
  const progressSection = `
    <div class="account-section"><h4>Mis avances</h4>
      <p class="feature-note">${progressInfo.checks
        ? `Tus fotos del antes y después, cómo te sentís y tus ${Number(progressInfo.attended || 0)} clases cumplidas.`
        : "Guardá tu foto del antes y mirá en unos meses cuánto avanzaste. Solo vos la ves."}</p>
      <button type="button" class="account-link-btn" id="account-progress">${progressInfo.checks ? "Ver mis avances" : "Empezar"}</button>
    </div>`;
  renderFeaturePanel(`<h3>Mi cuenta</h3>${stats}${upcomingHtml}${renew}${details}${progressSection}${firstVisit}${paymentsHtml}<div id="account-passkeys"></div>`);
  document.getElementById("account-first-visit")?.addEventListener("click", () => openReservationFeature("primera"));
  document.getElementById("account-details-form")?.addEventListener("submit", saveAccountDetails);
  document.getElementById("account-progress")?.addEventListener("click", () => openReservationFeature("avances"));
  renderPasskeySection();

  const select = document.getElementById("account-plan");
  const link = document.getElementById("account-renew-link");
  if (select && link) {
    const user = currentUser || {};
    const update = () => {
      const chosen = plans[Number(select.value)];
      const who = [user.name, user.last_name].filter(Boolean).join(" ");
      const text = `¡Hola ${gym.name}! Soy ${who}. Quiero ${plan.name ? "renovar" : "contratar"} el abono «${chosen.name}» (${formatMoney(chosen.price)}). ¿Me pasan el link de pago?`;
      link.href = `https://wa.me/${encodeURIComponent(gym.whatsapp)}?text=${encodeURIComponent(text)}`;
    };
    select.addEventListener("change", update);
    update();
  }
}

async function saveAccountDetails(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const status = document.getElementById("account-details-status");
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  status.className = "account-details-status";
  status.textContent = "Guardando...";
  let response;
  try {
    response = await apiCall("/me/details", {
      method: "PUT",
      body: JSON.stringify({
        birth_date: document.getElementById("account-birth").value,
        phone: document.getElementById("account-phone").value,
      }),
    });
  } catch (error) {
    response = { success: false, error: error?.message };
  }
  button.disabled = false;
  if (!response?.success) {
    status.className = "account-details-status error";
    status.textContent = response?.error || "No se pudo guardar. Probá de nuevo.";
    return;
  }
  if (currentUser) {
    currentUser.birth_date = response.birth_date;
    currentUser.phone = response.phone;
  }
  status.className = "account-details-status ok";
  status.textContent = response.birth_date ? "✓ Guardado. ¡Te vamos a saludar en tu cumple! 🎂" : "✓ Guardado.";
  renderMemberNudges(currentUser);
}

async function openReservationFeature(feature, triggerButton) {
  setQuickMenuActive(feature);

  if (feature !== "gymia") {
    stopSupportPolling();
    teardownChatEnterListeners();
  }

  if (feature === "clases") {
    toggleReservationView("clases");
    return;
  }

  const user = await ensureCurrentUser();
  if (!user) {
    toggleReservationView("clases");
    setQuickMenuActive("clases");
    redirectToAuth("login");
    return;
  }

  toggleReservationView(feature);

  if (feature === "gymia") {
    await renderChatFeature();
    return;
  }
  if (feature === "perfil") {
    await renderPerfilFeature();
    return;
  }
  if (feature === "cuenta") {
    await renderCuentaFeature();
    return;
  }
  if (feature === "avances") {
    await renderProgress({
      render: renderFeaturePanel,
      onNeedPassword: async () => {
        await openReservationFeature("perfil");
        const field = document.getElementById("reservation-password-actual");
        field?.scrollIntoView({ behavior: "smooth", block: "center" });
        field?.focus();
      },
      onChanged: (progress) => {
        if (currentUser?.progress) {
          currentUser.progress.checks = progress.checks.length;
          currentUser.progress.due = progress.due;
        }
      },
    });
    return;
  }
  if (feature === "primera") {
    await renderFirstVisit({
      render: renderFeaturePanel,
      subdomain: currentSubdomain,
      onBooked: () => refreshClassesAfterBooking(),
      onChanged: () => { if (currentUser) currentUser.has_intake = true; },
    });
    return;
  }
  await renderTurnosFeature();
}

function bindReservationActions() {
  window.openReservationFeature = openReservationFeature;
  window.logoutFromReservations = logoutFromReservations;

  const logoutButton = document.getElementById("reservation-logout-action");
  logoutButton?.addEventListener("click", logoutFromReservations);
}

async function initSessionAwareUi() {
  await updateSessionPanel();
  const params = new URLSearchParams(window.location.search);
  const linked = { turnos: "turnos", avances: "avances" }[params.get("ver")];
  if (linked && currentUser) {
    params.delete("ver");
    const rest = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${rest ? `?${rest}` : ""}`);
    openReservationFeature(linked);
    return;
  }
  openReservationFeature("clases");
}

async function hydrateFromSession() {
  const user = await ensureCurrentUser();
  if (!user) {
    return;
  }

  document.getElementById("client-name").value = user.name || "";
  document.getElementById("client-email").value = user.email || "";
}

function restorePendingBooking() {
  const pendingRaw = sessionStorage.getItem(PENDING_BOOKING_KEY);
  if (!pendingRaw || !getToken()) {
    return;
  }

  try {
    const pending = JSON.parse(pendingRaw);
    const dateValue = pending?.date || pending?.day || "";
    if (pending?.type && dateValue && pending?.time) {
      openModal(
        pending.type,
        dateValue,
        pending.time,
        pending.instructor || "Instructor",
        Number(pending.available || 0),
        pending.sessionId || null,
      );
    }
  } catch (_error) {
    sessionStorage.removeItem(PENDING_BOOKING_KEY);
  }
}

async function loadGymData() {
  try {
    const pathParts = window.location.pathname.split("/").filter((part) => part);
    const subdomain = pathParts[0] || "fitcenter";
    currentSubdomain = subdomain;

    const settings = await apiPublicCall(`/gym/public/${subdomain}`);
    document.getElementById("gym-name").textContent = settings.gym_name || "Mi Gimnasio";
    document.getElementById("footer-gym-name").textContent = settings.gym_name || "Mi Gimnasio";
    document.getElementById("gym-contact").textContent = [
      settings.address && `📍 ${settings.address}`,
      settings.phone && `📞 ${settings.phone}`,
    ].filter(Boolean).join("  ·  ");

    if (settings.gym_subdomain) {
      setupInstallableApp({
        subdomain: settings.gym_subdomain,
        gymName: settings.gym_name,
        themeColor: settings.primary_color,
      });
    }

    if (settings.logo_url) {
      document.getElementById("gym-logo").src = settings.logo_url;
      document.getElementById("gym-logo").style.display = "block";
    }

    renderGymInfo(settings);
    renderPartnerPromo();
    classesData = await fetchClasses(subdomain);
    populateClassTypeOptions();
    populateBranchOptions();
    renderClasses();
    openLinkedClass();
  } catch (_error) {
    document.getElementById("classes-container").innerHTML =
      "<p style='text-align:center; color:red; padding:40px;'>Error al cargar datos del gimnasio</p>";
  }
}

function bindClassButtons() {
  const open = (event, selector) => {
    const button = event.target instanceof Element ? event.target.closest(selector) : null;
    if (!button) return;
    const d = button.dataset;
    openModal(d.type, d.date, d.time, d.instructor, Number(d.available), d.session ? Number(d.session) : null);
  };
  document.getElementById("classes-container")?.addEventListener("click", (event) => open(event, ".btn-reserve"));
  document.getElementById("next-classes")?.addEventListener("click", (event) => open(event, ".next-card"));
}

function init() {
  bindClassButtons();
  window.openModal = openModal;
  window.closeModal = closeModal;
  window.submitBooking = submitBooking;
  window.loginFromReservation = redirectToAuth;
  bindReservationActions();
  bindClassFilters();
  renewSessionIfNeeded();
  loadGymData();
  initSessionAwareUi();
  hydrateFromSession();
  restorePendingBooking();
}

document.addEventListener("DOMContentLoaded", () => {
  applyBrand();
  init();
});
