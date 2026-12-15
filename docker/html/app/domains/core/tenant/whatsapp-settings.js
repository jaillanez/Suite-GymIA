import { escapeHtml } from '../../../core/security/html.js';

const INPUT = 'width:100%; padding:10px; background:var(--card); border:1px solid var(--border); border-radius:8px; color:var(--text); font:inherit; font-size:13px;';
const LABEL = 'display:block; font-size:12px; color:var(--text-muted); margin-bottom:4px;';
const ERROR = 'display:block; min-height:14px; font-size:11px; color:var(--danger); margin-top:2px;';
const BTN = 'padding:9px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer; font-size:13px;';
const BTN_PRIMARY = 'padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-size:13px; font-weight:600;';
const STATUS = {
  sent: ['Enviado', 'var(--success)'],
  failed: ['Falló', 'var(--danger)'],
  skipped: ['No enviado', 'var(--orange)'],
  pending: ['Enviando', 'var(--text-muted)'],
};

function formatDate(iso) {
  const [y, m, d] = String(iso || '').slice(0, 10).split('-');
  return y ? `${d}/${m}/${y}` : '-';
}

function field(name, label, value, extra = '') {
  return `
    <label style="display:block;">
      <span style="${LABEL}">${label}</span>
      <input name="${name}" value="${escapeHtml(value ?? '')}" ${extra} style="${INPUT}">
      <span data-error-for="${name}" style="${ERROR}"></span>
    </label>`;
}

/** Aviso automático por WhatsApp (vencimiento del abono), dentro de Config. Gimnasio. */
export function createWhatsappSettingsHandlers({ apiCall }) {
  let data = null;
  const root = () => document.getElementById('gym-whatsapp');

  async function loadWhatsappSettings() {
    if (!root()) return;
    const response = await apiCall('/v1/admin/whatsapp');
    if (!response?.settings) {
      root().innerHTML = `<p style="font-size:13px; color:var(--text-muted);">${escapeHtml(response?.error || 'No se pudo cargar la configuración de WhatsApp.')}</p>`;
      return;
    }
    data = response;
    render();
  }

  function renderRecent() {
    if (!data.recent.length) return '<p style="font-size:13px; color:var(--text-muted);">Todavía no se mandó ningún aviso.</p>';
    const rows = data.recent.map((item) => {
      const [text, color] = STATUS[item.status] || [item.status, 'var(--text-muted)'];
      return `
        <li style="display:flex; flex-wrap:wrap; gap:8px; justify-content:space-between; padding:6px 0; border-top:1px solid var(--border); font-size:13px;">
          <span><strong>${escapeHtml(item.member_name || 'Alumno')}</strong> · vence ${escapeHtml(formatDate(item.plan_end_date))}</span>
          <span style="color:${color}; font-weight:700;">${escapeHtml(text)}${item.error ? ` <span style="font-weight:400; color:var(--text-muted);">· ${escapeHtml(item.error)}</span>` : ''}</span>
        </li>`;
    }).join('');
    return `<ul style="list-style:none;">${rows}</ul>`;
  }

  function render(message = '', ok = true) {
    const s = data.settings;
    root().innerHTML = `
      <p style="font-size:13px; color:var(--text-muted); margin-bottom:12px;">
        Manda solo un WhatsApp a cada alumno cuando faltan unos días para que venza su abono y todavía no lo renovó.
        Usa la API oficial de WhatsApp (Meta): hace falta una cuenta de WhatsApp Business con el número del gimnasio
        y una plantilla aprobada con 4 datos, en este orden: <strong>{{1}}</strong> nombre, <strong>{{2}}</strong> abono,
        <strong>{{3}}</strong> gimnasio y <strong>{{4}}</strong> fecha de vencimiento.<br>
        Ejemplo: «Hola {{1}}, tu abono {{2}} en {{3}} vence el {{4}}. Renovalo para seguir reservando tus clases.»
      </p>
      <form data-role="wa-form" novalidate style="display:grid; gap:10px;">
        <label style="display:flex; gap:10px; align-items:center; font-size:14px; cursor:pointer;">
          <input type="checkbox" name="enabled" ${s.enabled ? 'checked' : ''} style="accent-color:var(--teal); width:18px; height:18px;">
          Mandar el aviso automático
        </label>
        <span data-error-for="enabled" style="${ERROR}"></span>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:10px;">
          ${field('phone_number_id', 'Phone Number ID (de Meta)', s.phone_number_id, 'inputmode="numeric" autocomplete="off"')}
          ${field('access_token', s.token_configured ? `Token de acceso (cargado ${escapeHtml(s.token_hint || '')})` : 'Token de acceso', '',
            `type="password" autocomplete="off" placeholder="${s.token_configured ? 'Dejar vacío para no cambiarlo' : 'Pegá el token permanente'}"`)}
          ${field('template_name', 'Nombre de la plantilla', s.template_name, 'autocomplete="off" placeholder="vencimiento_abono"')}
          ${field('template_language', 'Idioma de la plantilla', s.template_language, 'autocomplete="off" placeholder="es_AR"')}
          ${field('days_before', 'Días antes del vencimiento', s.days_before, 'type="number" min="1" max="15"')}
          ${field('send_hour', 'Hora de envío (0 a 23)', s.send_hour, 'type="number" min="0" max="23"')}
        </div>
        ${s.token_configured ? `<label style="display:flex; gap:8px; align-items:center; font-size:12px; color:var(--text-muted);"><input type="checkbox" name="clear_token"> Borrar el token cargado</label>` : ''}
        <div data-role="wa-message" role="status" aria-live="polite" style="font-size:13px; color:${ok ? 'var(--success)' : 'var(--danger)'};">${escapeHtml(message)}</div>
        <div style="display:flex; justify-content:flex-end;"><button type="submit" style="${BTN_PRIMARY}">Guardar WhatsApp</button></div>
      </form>
      <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end; margin-top:14px; padding-top:14px; border-top:1px solid var(--border);">
        <label style="flex:1; min-width:200px;"><span style="${LABEL}">Mandar una prueba a</span>
          <input data-role="wa-test-phone" type="tel" placeholder="Tu celular, ej. 264 555-1234" style="${INPUT}"></label>
        <button type="button" data-action="wa-test" style="${BTN}" ${data.missing.length ? 'disabled' : ''}>Enviar prueba</button>
        <button type="button" data-action="wa-run" style="${BTN}" ${s.enabled ? '' : 'disabled'}>Mandar los pendientes ahora</button>
      </div>
      <h5 style="font-size:13px; margin:16px 0 6px;">Últimos avisos</h5>
      ${renderRecent()}`;
    bind();
  }

  function showMessage(text, ok) {
    const slot = root().querySelector('[data-role="wa-message"]');
    slot.textContent = text;
    slot.style.color = ok ? 'var(--success)' : 'var(--danger)';
  }

  function bind() {
    const form = root().querySelector('[data-role="wa-form"]');
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const payload = {
        enabled: form.elements.enabled.checked,
        phone_number_id: form.elements.phone_number_id.value.trim(),
        template_name: form.elements.template_name.value.trim(),
        template_language: form.elements.template_language.value.trim(),
        days_before: form.elements.days_before.value,
        send_hour: form.elements.send_hour.value,
      };
      if (form.elements.access_token.value.trim()) payload.access_token = form.elements.access_token.value.trim();
      if (form.elements.clear_token?.checked) payload.clear_token = true;
      const response = await apiCall('/v1/admin/whatsapp', { method: 'PUT', body: JSON.stringify(payload) });
      if (!response?.success) {
        form.querySelectorAll('[data-error-for]').forEach((slot) => (slot.textContent = response?.fields?.[slot.dataset.errorFor] || ''));
        showMessage(response?.error || 'No se pudo guardar.', false);
        return;
      }
      data = response;
      render(response.settings.enabled ? 'Guardado: el aviso automático está activado.' : 'Guardado: el aviso automático está apagado.');
    });

    const testButton = root().querySelector('[data-action="wa-test"]');
    testButton.addEventListener('click', async () => {
      const phone = root().querySelector('[data-role="wa-test-phone"]').value;
      testButton.disabled = true;
      const response = await apiCall('/v1/admin/whatsapp/test', { method: 'POST', body: JSON.stringify({ phone }) });
      testButton.disabled = false;
      showMessage(response?.success ? 'Prueba enviada: revisá el WhatsApp de ese celular.' : response?.error || 'No se pudo enviar la prueba.', Boolean(response?.success));
    });

    const runButton = root().querySelector('[data-action="wa-run"]');
    runButton.addEventListener('click', async () => {
      runButton.disabled = true;
      const response = await apiCall('/v1/admin/whatsapp/run', { method: 'POST' });
      if (!response?.success) {
        runButton.disabled = false;
        showMessage(response?.error || 'No se pudieron mandar los avisos.', false);
        return;
      }
      const { sent, failed, skipped } = response.summary;
      data = response;
      render(`Listo: ${sent} enviado(s), ${failed} con error, ${skipped} sin celular válido.`, failed === 0);
    });
  }

  return { loadWhatsappSettings };
}
