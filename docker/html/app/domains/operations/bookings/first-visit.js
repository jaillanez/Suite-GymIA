import { apiCall } from "../../../infrastructure/http/api-client.js";
import { escapeHtml } from "../../../core/security/html.js";

/**
 * «Primera visita»: cinco preguntas (sin peso ni altura) y una recomendación de profe, frecuencia y clases.
 * La recomendación la arman reglas fijas del servidor con las especialidades que cargó el estudio; no hay IA.
 */

const DISMISS_PREFIX = "gymia_first_visit_dismissed:";

export function firstVisitDismissed(user) {
  return localStorage.getItem(`${DISMISS_PREFIX}${user?.id}`) === "1";
}

export function dismissFirstVisit(user) {
  localStorage.setItem(`${DISMISS_PREFIX}${user?.id}`, "1");
}

/**
 * @param {{ render: (html: string) => void, subdomain: string, onBooked?: () => void, onChanged?: () => void }} deps
 */
export async function renderFirstVisit({ render, subdomain, onBooked, onChanged }) {
  render('<h3>Primera visita</h3><p class="feature-note">Cargando...</p>');
  const data = await apiCall("/me/intake");
  if (!data?.questions) {
    render(`<h3>Primera visita</h3><p class="feature-note">${escapeHtml(data?.error || "No se pudo cargar. Probá de nuevo en un rato.")}</p>`);
    return;
  }
  const panel = () => document.getElementById("reservation-feature-panel");

  function showForm(answers) {
    const value = (key) => answers?.[key];
    const question = (q) => `
      <fieldset class="intake-q">
        <legend>${escapeHtml(q.label)}${q.multiple ? ' <small>(podés elegir varias)</small>' : ""}</legend>
        <div class="intake-opts">${q.options.map((opt) => {
          const current = value(q.key);
          const checked = q.multiple ? (current || []).includes(opt.value) : current === opt.value;
          return `<label><input type="${q.multiple ? "checkbox" : "radio"}" name="${escapeHtml(q.key)}" value="${escapeHtml(opt.value)}" ${checked ? "checked" : ""}> ${escapeHtml(opt.label)}</label>`;
        }).join("")}</div>
      </fieldset>`;
    render(`
      <h3>Primera visita</h3>
      <p class="feature-note">Contanos un poco de vos y te recomendamos con qué profe empezar, cuántas veces venir y clases con lugar. Son 5 preguntas.</p>
      <form id="intake-form" novalidate>
        ${data.questions.map(question).join("")}
        <label class="intake-notes" for="intake-notes">¿Algo más que tu profe deba saber? <small>(opcional)</small></label>
        <textarea id="intake-notes" maxlength="300" rows="2" placeholder="Ej.: me operaron la rodilla hace un año">${escapeHtml(value("notes") || "")}</textarea>
        <p class="feature-note" style="margin-top:8px;">🔒 Tus respuestas las ven solo vos y el estudio. Podés borrarlas cuando quieras.</p>
        <div id="intake-error" role="alert" class="intake-error"></div>
        <button type="submit" class="intake-submit">Ver mi recomendación</button>
      </form>`);
    const form = document.getElementById("intake-form");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const body = { notes: document.getElementById("intake-notes").value };
      data.questions.forEach((q) => {
        const picked = [...form.querySelectorAll(`input[name="${q.key}"]:checked`)].map((input) => input.value);
        body[q.key] = q.multiple ? picked : picked[0] || "";
      });
      const button = form.querySelector(".intake-submit");
      button.disabled = true;
      button.textContent = "Buscando...";
      const saved = await apiCall("/me/intake", { method: "POST", body: JSON.stringify(body) });
      if (!saved?.success) {
        button.disabled = false;
        button.textContent = "Ver mi recomendación";
        document.getElementById("intake-error").textContent = saved?.error || "No se pudo guardar.";
        return;
      }
      Object.assign(data, saved);
      onChanged?.();
      showResult();
      panel()?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function showResult() {
    const { instructors = [], advice = [], classes = [], time_matched: timeMatched = true } = data.recommendation || {};
    const teachers = instructors.length ? `
      <div class="account-section"><h4>${instructors.length > 1 ? "Profes para vos" : "Tu profe ideal"}</h4>
        <div class="instructors">${instructors.map((t) => `
          <div class="instructor">
            <div class="instructor-head">
              <span class="instructor-avatar" aria-hidden="true">${escapeHtml(t.name.trim().charAt(0).toUpperCase())}</span>
              <strong>${escapeHtml(t.name)}</strong>
            </div>
            <div class="spec-chips">${t.matched.map((s) => `<span class="spec-chip">✓ ${escapeHtml(s)}</span>`).join("")}</div>
            ${t.bio ? `<p>${escapeHtml(t.bio)}</p>` : ""}
          </div>`).join("")}</div>
      </div>` : "";
    const classList = classes.length ? `
      <div class="account-section"><h4>Clases para empezar</h4>
        ${timeMatched ? "" : '<p class="feature-note">En el horario que elegiste no encontramos lugar; estas son las más cercanas.</p>'}
        <ul class="account-list intake-classes">${classes.map((c) => `
          <li data-session="${Number(c.session_id)}">
            <span><strong>${escapeHtml(c.class_type)}</strong> ${escapeHtml(c.when)}<br>
              <small>${escapeHtml([c.instructor && `con ${c.instructor}`, c.branch_name].filter(Boolean).join(" · "))}${c.free === 1 ? " · ¡queda 1 lugar!" : ""}</small></span>
            <button type="button" data-book="${Number(c.session_id)}">Reservar</button>
          </li>`).join("")}</ul>
      </div>` : '<p class="feature-note">Por ahora no encontramos clases con lugar en las próximas dos semanas. Mirá la lista de clases o escribinos.</p>';
    render(`
      <h3>Tu recomendación</h3>
      ${instructors.length ? "" : '<p class="feature-note">Cualquiera de nuestros profes te va a acompañar muy bien.</p>'}
      ${teachers}
      ${advice.length ? `<div class="account-section"><h4>Para tener en cuenta</h4><ul class="intake-advice">${advice.map((tip) => `<li>${escapeHtml(tip)}</li>`).join("")}</ul></div>` : ""}
      ${classList}
      <div class="intake-actions">
        <button type="button" data-intake="edit">Cambiar mis respuestas</button>
        <button type="button" data-intake="delete" class="link">Borrar mis respuestas</button>
      </div>`);
    const root = panel();
    root.querySelector('[data-intake="edit"]').addEventListener("click", () => showForm(data.answers));
    root.querySelector('[data-intake="delete"]').addEventListener("click", async () => {
      if (!confirm("¿Borrar tus respuestas de «Primera visita»? El estudio ya no las va a ver.")) return;
      const done = await apiCall("/me/intake", { method: "DELETE" });
      if (!done?.success) return;
      data.answers = null;
      data.recommendation = null;
      onChanged?.();
      showForm(null);
    });
    root.querySelectorAll("[data-book]").forEach((button) => button.addEventListener("click", async () => {
      const row = button.closest("li");
      button.disabled = true;
      button.textContent = "Reservando...";
      const booking = await apiCall("/gym/classes/book", {
        method: "POST",
        body: JSON.stringify({ session_id: Number(button.dataset.book), subdomain }),
      });
      if (!booking?.success) {
        button.disabled = false;
        button.textContent = "Reservar";
        row.insertAdjacentHTML("beforeend", `<small class="intake-error" style="flex-basis:100%;">${escapeHtml(booking?.error || "No se pudo reservar")}</small>`);
        return;
      }
      button.replaceWith(Object.assign(document.createElement("strong"), {
        className: "intake-booked",
        textContent: booking.booking?.status === "waitlist" ? "En lista de espera" : "✓ Reservada",
      }));
      onBooked?.();
    }));
  }

  if (data.answers) showResult();
  else showForm(null);
}
