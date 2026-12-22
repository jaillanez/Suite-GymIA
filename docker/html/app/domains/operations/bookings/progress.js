import { apiCall, apiCallRaw } from "../../../infrastructure/http/api-client.js";
import { escapeHtml } from "../../../core/security/html.js";

/**
 * «Mis avances»: la foto del antes y las de cada control (a los 3 meses y después cada 5), tres preguntas de
 * cómo se siente (espalda, energía, flexibilidad, de 1 a 5) y las clases cumplidas. Las fotos son privadas:
 * se piden con la sesión (no hay links públicos) y el estudio las ve solo si la alumna elige compartir.
 */

const BASELINE_DISMISS_PREFIX = "gymia_progress_baseline_dismissed:";
const MILESTONE_SEEN_PREFIX = "gymia_milestone_seen:";

export function baselineDismissed(user) {
  return localStorage.getItem(`${BASELINE_DISMISS_PREFIX}${user?.id}`) === "1";
}

export function dismissBaseline(user) {
  localStorage.setItem(`${BASELINE_DISMISS_PREFIX}${user?.id}`, "1");
}

/** El festejo más alto ya cruzado que la alumna todavía no vio en este celular. */
export function unseenMilestone(user) {
  const reached = user?.progress?.milestone;
  if (!reached) return null;
  const seen = Number(localStorage.getItem(`${MILESTONE_SEEN_PREFIX}${user.id}`) || 0);
  return reached > seen ? reached : null;
}

export function markMilestoneSeen(user, milestone) {
  localStorage.setItem(`${MILESTONE_SEEN_PREFIX}${user.id}`, String(milestone));
}

function longDate(iso) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("es-AR", { day: "numeric", month: "short", year: "numeric" });
}

/** Trae la foto con la sesión y recién ahí crea la imagen (así no hay una URL pública ni un recuadro roto). */
export async function loadPhoto(slot, endpoint) {
  try {
    const response = await apiCallRaw(endpoint);
    if (!response.ok) throw new Error("sin foto");
    const url = URL.createObjectURL(await response.blob());
    const img = document.createElement("img");
    img.alt = slot.dataset.alt || "Foto de avance";
    img.addEventListener("load", () => URL.revokeObjectURL(url), { once: true });
    img.src = url;
    slot.replaceChildren(img);
    slot.classList.remove("loading");
  } catch (_error) {
    slot.textContent = "No se pudo cargar la foto";
    slot.className = "progress-photo-missing";
  }
}

/**
 * @param {{ render: (html: string) => void, onChanged?: (progress: object) => void, onNeedPassword?: () => void }} deps
 */
export async function renderProgress({ render, onChanged, onNeedPassword }) {
  render('<h3>Mis avances</h3><p class="feature-note">Cargando...</p>');
  let data = await apiCall("/me/progress");
  if (data?.code === "own_password_required") {
    render(`<h3>Mis avances</h3>
      <div class="progress-intro"><p><strong>🔒 Primero, tu propia contraseña</strong>
      Tu contraseña la cargó el estudio. Para que nadie más pueda ver tus fotos, elegí una nueva que sepas solo vos.</p>
      <button type="button" class="intake-submit" id="progress-own-password">Cambiar mi contraseña</button></div>`);
    document.getElementById("progress-own-password")?.addEventListener("click", () => onNeedPassword?.());
    return;
  }
  if (!data?.questions) {
    render(`<h3>Mis avances</h3><p class="feature-note">${escapeHtml(data?.error || "No se pudo cargar. Probá de nuevo en un rato.")}</p>`);
    return;
  }
  const panel = () => document.getElementById("reservation-feature-panel");

  function photoCard(check, label) {
    return `<figure class="progress-photo">
        ${check?.has_photo
          ? `<div class="progress-photo-slot loading" data-photo="${Number(check.id)}" data-alt="${escapeHtml(label)}">Cargando foto...</div>`
          : '<div class="progress-photo-missing">Sin foto</div>'}
        <figcaption><strong>${escapeHtml(label)}</strong>${check ? ` · ${escapeHtml(longDate(check.taken_on))}` : ""}</figcaption>
      </figure>`;
  }

  function scale(q) {
    return `
      <fieldset class="progress-q">
        <legend>${escapeHtml(q.label)} <small>(opcional)</small></legend>
        <div class="progress-scale">
          ${[1, 2, 3, 4, 5].map((n) => `<label><input type="radio" name="${escapeHtml(q.key)}" value="${n}"><span>${n}</span></label>`).join("")}
        </div>
        <div class="progress-scale-hints"><span>${escapeHtml(q.low)}</span><span>${escapeHtml(q.high)}</span></div>
      </fieldset>`;
  }

  function show(message) {
    const checks = data.checks || [];
    const first = checks[0];
    const last = checks.length > 1 ? checks[checks.length - 1] : null;
    const firstWithPhoto = checks.find((c) => c.has_photo);
    const lastWithPhoto = [...checks].reverse().find((c) => c.has_photo && c !== firstWithPhoto);
    const milestone = data.next_milestone;
    const pct = milestone ? Math.min(100, Math.round((data.attended / milestone) * 100)) : 100;

    const classes = `
      <div class="progress-classes">
        <div><strong>${Number(data.attended)}</strong> ${data.attended === 1 ? "clase" : "clases"} 💪</div>
        ${milestone ? `<div class="progress-bar" role="progressbar" aria-valuenow="${Number(data.attended)}" aria-valuemin="0" aria-valuemax="${Number(milestone)}" aria-label="Clases hasta el próximo festejo"><span style="width:${pct}%"></span></div>
        <small>Te ${milestone - data.attended === 1 ? "falta 1 clase" : `faltan ${milestone - data.attended} clases`} para festejar las ${Number(milestone)}.</small>` : ""}
      </div>`;

    let summary = "";
    if (!first) {
      summary = `<div class="progress-intro">
          <p><strong>📸 Empezá con tu foto del antes</strong>
          En pilates cambian la postura, la espalda y cómo te sentís. Una foto de perfil hoy y otra en unos meses te muestran cuánto avanzaste.</p>
          <ul><li>De perfil, de pies a cabeza, con ropa ajustada.</li><li>Siempre en el mismo lugar, con la misma luz.</li><li>Si no querés foto, contestá solo las preguntas.</li></ul>
        </div>`;
    } else {
      const compare = (data.comparison || []).map((r) => `<li><span>${escapeHtml(r.short)}</span>
          <strong>${Number(r.before)} → ${Number(r.after)}</strong> ${r.change === "mejor" ? "⬆️" : r.change === "igual" ? "＝" : "⬇️"}</li>`).join("");
      const due = data.due
        ? '<p class="progress-due">📸 ¡Es momento de tu control de avance!</p>'
        : `<p class="feature-note">Próximo control: ${escapeHtml(longDate(data.next_due))}. Te avisamos ese día.</p>`;
      summary = `
        ${firstWithPhoto ? `<div class="progress-compare">${photoCard(firstWithPhoto, "Antes")}${photoCard(lastWithPhoto, lastWithPhoto ? "Ahora" : "Tu próxima foto")}</div>` : ""}
        ${compare ? `<h4>Cómo te sentís (de 1 a 5)</h4><ul class="progress-changes">${compare}</ul>` : ""}
        ${data.months ? `<p class="feature-note">Llevás ${data.months} ${data.months === 1 ? "mes" : "meses"} desde tu primer control.</p>` : ""}
        ${due}`;
    }

    const formTitle = first ? "Nuevo control" : "Tu foto del antes";
    const open = !first || data.due;
    const form = `
      <details class="progress-form-wrap" ${open ? "open" : ""}>
      <summary>${open ? formTitle : "Cargar un control ahora"}</summary>
      <form id="progress-form" class="progress-form" novalidate>
        <label class="progress-file">
          <input type="file" id="progress-photo" accept="image/jpeg,image/png,image/webp">
          <span>📷 ${first ? "Sacar o elegir la foto" : "Sacar o elegir tu foto del antes"}</span>
        </label>
        <div id="progress-preview" class="progress-preview-slot"></div>
        ${data.questions.map(scale).join("")}
        <label class="progress-note">Algo que quieras anotar (opcional)
          <textarea id="progress-note" maxlength="300" rows="2" placeholder="Ej.: ya no me duele al levantarme"></textarea></label>
        <p class="progress-status" role="status" aria-live="polite"></p>
        <button type="submit" class="intake-submit">Guardar</button>
      </form>
      </details>`;

    const history = checks.length ? `
      <details class="progress-history"><summary>Todos mis controles (${checks.length})</summary>
        <ul>${checks.map((c, i) => `<li><span>${i === 0 ? "Antes" : `Control ${i}`} · ${escapeHtml(longDate(c.taken_on))}${c.has_photo ? " · 📷" : ""}${c.note ? ` · «${escapeHtml(c.note)}»` : ""}</span>
          <button type="button" class="link" data-delete="${Number(c.id)}">Borrar</button></li>`).join("")}</ul>
      </details>` : "";

    const share = `
      <label class="progress-share"><input type="checkbox" id="progress-share" ${data.shared ? "checked" : ""}>
        <span><strong>Compartir mis avances con el estudio</strong>
        ${data.shared ? "El estudio ve tus fotos y respuestas para acompañarte mejor." : "Por ahora solo vos ves tus fotos y respuestas."} Podés cambiarlo cuando quieras.</span></label>`;

    render(`<h3>Mis avances</h3>${message ? `<p class="progress-status ok" role="status">${escapeHtml(message)}</p>` : ""}${classes}${summary}${form}${share}${history}`);
    bind();
  }

  function bind() {
    const root = panel();
    root.querySelectorAll("[data-photo]").forEach((slot) => loadPhoto(slot, `/me/progress/${slot.dataset.photo}/photo`));
    const file = root.querySelector("#progress-photo");
    const preview = root.querySelector("#progress-preview");
    file?.addEventListener("change", () => {
      const old = preview.querySelector("img");
      if (old) URL.revokeObjectURL(old.src);
      const chosen = file.files?.[0];
      if (!chosen) {
        preview.replaceChildren();
        return;
      }
      const img = document.createElement("img");
      img.className = "progress-preview";
      img.alt = "Foto elegida";
      img.src = URL.createObjectURL(chosen);
      preview.replaceChildren(img);
    });
    root.querySelector("#progress-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const status = form.querySelector(".progress-status");
      const button = form.querySelector('button[type="submit"]');
      const body = new FormData();
      if (file.files?.[0]) body.append("photo", file.files[0]);
      data.questions.forEach((q) => {
        const checked = form.querySelector(`input[name="${q.key}"]:checked`);
        if (checked) body.append(q.key, checked.value);
      });
      body.append("note", form.querySelector("#progress-note").value);
      button.disabled = true;
      status.className = "progress-status";
      status.textContent = file.files?.[0] ? "Subiendo tu foto..." : "Guardando...";
      const response = await apiCall("/me/progress", { method: "POST", body, timeoutMs: 60000 });
      button.disabled = false;
      if (!response?.success) {
        status.className = "progress-status error";
        status.textContent = response?.error || "No se pudo guardar. Probá de nuevo.";
        return;
      }
      const wasFirst = !(data.checks || []).length;
      data = response;
      onChanged?.(data);
      show(wasFirst ? "✓ Guardamos tu foto del antes. En 3 meses te avisamos para el próximo control." : "✓ Control guardado. ¡Mirá cuánto avanzaste!");
    });
    root.querySelector("#progress-share")?.addEventListener("change", async (event) => {
      const box = event.currentTarget;
      box.disabled = true;
      const response = await apiCall("/me/progress/share", { method: "PUT", body: JSON.stringify({ shared: box.checked }) });
      box.disabled = false;
      if (response?.success) {
        data.shared = response.shared;
        show(response.shared ? "✓ Ahora el estudio puede ver tus avances." : "✓ Tus avances quedan solo para vos.");
      } else {
        box.checked = !box.checked;
      }
    });
    root.querySelectorAll("[data-delete]").forEach((button) => button.addEventListener("click", async () => {
      if (!confirm("¿Borrar este control y su foto? No se puede deshacer.")) return;
      const response = await apiCall(`/me/progress/${button.dataset.delete}`, { method: "DELETE" });
      if (response?.success) {
        data = await apiCall("/me/progress");
        onChanged?.(data);
        show("✓ Control borrado.");
      }
    }));
  }

  show();
}
