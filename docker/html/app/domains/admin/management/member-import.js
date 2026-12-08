import { escapeHtml } from "../../../core/security/html.js";

const IMPORT_TIMEOUT_MS = 60000;
const MAX_ROWS_SHOWN = 200;

const STATUS_LABELS = {
  create: { text: "Nuevo", color: "var(--success)", bg: "rgba(78,205,196,0.15)" },
  existing: { text: "Ya existe", color: "var(--text-muted)", bg: "var(--bg3)" },
  error: { text: "Error", color: "var(--danger)", bg: "rgba(255,107,107,0.15)" },
};

const BOX_STYLE = "padding:16px; background:var(--bg3); border-radius:12px; border:1px solid var(--border); margin-bottom:20px;";
const BTN_PRIMARY = "padding:9px 14px; background:var(--teal); border:none; border-radius:8px; color:#fff; cursor:pointer; font-weight:600;";
const BTN_SECONDARY = "padding:9px 14px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;";
const CELL = "padding:8px; font-size:12px; border-bottom:1px solid var(--border); text-align:left;";

/**
 * Importación de socios desde .xlsx/.csv en tres pasos: archivo → columnas → validación/importación.
 * @param {HTMLElement} root contenedor donde se monta
 * @param {{ apiCall: Function, onImported?: () => void }} deps
 */
export function mountMemberImport(root, { apiCall, onImported }) {
  if (!root) return;

  /** @type {File|null} */
  let file = null;
  let preview = null;
  let mapping = {};

  root.innerHTML = `
    <div style="${BOX_STYLE}">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
        <div>
          <h4 style="font-size:14px;">Importar socios desde Excel</h4>
          <div style="font-size:12px; color:var(--text-muted); margin-top:4px;">Subí la planilla exportada de tu sistema anterior (.xlsx o .csv). Nada se guarda hasta que confirmes.</div>
        </div>
        <button type="button" data-action="toggle" aria-expanded="false" style="${BTN_SECONDARY}">Importar</button>
      </div>
      <div data-role="body" hidden style="margin-top:14px;">
        <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
          <input type="file" data-role="file" accept=".xlsx,.csv" aria-label="Planilla de socios">
          <button type="button" data-action="analyze" style="${BTN_PRIMARY}">Analizar archivo</button>
        </div>
        <div data-role="message" role="status" aria-live="polite" style="margin-top:10px; font-size:13px;"></div>
        <div data-role="mapping" style="margin-top:14px;"></div>
        <div data-role="result" style="margin-top:14px;"></div>
      </div>
    </div>
  `;

  const $ = (selector) => root.querySelector(selector);
  const body = $('[data-role="body"]');
  const toggle = $('[data-action="toggle"]');
  const fileInput = $('[data-role="file"]');
  const message = $('[data-role="message"]');
  const mappingBox = $('[data-role="mapping"]');
  const resultBox = $('[data-role="result"]');

  function showMessage(text, kind = "info") {
    const color = kind === "error" ? "var(--danger)" : kind === "success" ? "var(--success)" : "var(--text-muted)";
    message.style.color = color;
    message.textContent = text || "";
  }

  function setBusy(button, busy, busyText) {
    if (!button) return;
    if (busy) {
      button.dataset.label = button.textContent;
      button.textContent = busyText;
    } else if (button.dataset.label) {
      button.textContent = button.dataset.label;
    }
    button.disabled = busy;
  }

  function formData(extra = {}) {
    const data = new FormData();
    data.append("file", file);
    Object.entries(extra).forEach(([key, value]) => data.append(key, value));
    return data;
  }

  toggle.addEventListener("click", () => {
    const open = body.hidden;
    body.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.textContent = open ? "Cerrar" : "Importar";
  });

  fileInput.addEventListener("change", () => {
    file = fileInput.files?.[0] || null;
    preview = null;
    mappingBox.innerHTML = "";
    resultBox.innerHTML = "";
    showMessage("");
  });

  $('[data-action="analyze"]').addEventListener("click", async (event) => {
    if (!file) {
      showMessage("Elegí un archivo .xlsx o .csv.", "error");
      return;
    }
    const button = event.currentTarget;
    setBusy(button, true, "Analizando...");
    resultBox.innerHTML = "";
    const response = await apiCall("/v1/admin/members/import/preview", {
      method: "POST",
      body: formData(),
      timeoutMs: IMPORT_TIMEOUT_MS,
    });
    setBusy(button, false);
    if (!response || response.error || !response.headers) {
      mappingBox.innerHTML = "";
      showMessage(response?.error || "No se pudo analizar el archivo.", "error");
      return;
    }
    preview = response;
    mapping = { ...response.suggested_mapping };
    showMessage(`${response.total_rows} filas encontradas. Revisá qué columna corresponde a cada dato.`);
    renderMapping();
  });

  function renderMapping() {
    const columnOptions = (selected) =>
      [`<option value="">— No importar —</option>`]
        .concat(
          preview.headers.map(
            (header, idx) =>
              `<option value="${idx}" ${selected === idx ? "selected" : ""}>${escapeHtml(header || `Columna ${idx + 1}`)}</option>`,
          ),
        )
        .join("");

    const fieldRows = preview.fields
      .map(
        (field) => `
        <label style="display:grid; grid-template-columns:220px 1fr; gap:10px; align-items:center; font-size:13px;">
          <span>${escapeHtml(field.label)}${field.required ? ' <span style="color:var(--danger);">*</span>' : ""}</span>
          <select data-field="${escapeHtml(field.key)}" style="padding:8px; border:1px solid var(--border); border-radius:8px; background:var(--card); color:var(--text);">
            ${columnOptions(mapping[field.key])}
          </select>
        </label>`,
      )
      .join("");

    const sampleHead = preview.headers.map((h, idx) => `<th style="${CELL}">${escapeHtml(h || `Columna ${idx + 1}`)}</th>`).join("");
    const sampleBody = preview.sample_rows
      .map((row) => `<tr>${row.map((value) => `<td style="${CELL}">${escapeHtml(value ?? "")}</td>`).join("")}</tr>`)
      .join("");

    mappingBox.innerHTML = `
      <div style="display:grid; gap:8px;">${fieldRows}</div>
      <div style="margin-top:14px; font-size:12px; color:var(--text-muted);">Primeras filas del archivo:</div>
      <div style="overflow-x:auto; margin-top:6px; background:var(--card); border-radius:8px;">
        <table style="width:100%; border-collapse:collapse;"><thead><tr>${sampleHead}</tr></thead><tbody>${sampleBody}</tbody></table>
      </div>
      <div style="margin-top:14px;">
        <button type="button" data-action="validate" style="${BTN_PRIMARY}">Validar socios</button>
      </div>
    `;

    mappingBox.querySelectorAll("select[data-field]").forEach((select) => {
      select.addEventListener("change", () => {
        mapping[select.dataset.field] = select.value === "" ? null : Number(select.value);
        resultBox.innerHTML = "";
      });
    });
    mappingBox.querySelector('[data-action="validate"]').addEventListener("click", (event) => runImport(true, event.currentTarget));
  }

  async function runImport(dryRun, button) {
    setBusy(button, true, dryRun ? "Validando..." : "Importando...");
    const response = await apiCall("/v1/admin/members/import", {
      method: "POST",
      body: formData({ mapping: JSON.stringify(mapping), dry_run: String(dryRun) }),
      timeoutMs: IMPORT_TIMEOUT_MS,
    });
    setBusy(button, false);
    if (!response || response.error || !response.summary) {
      showMessage(response?.error || "No se pudo procesar la importación.", "error");
      return;
    }
    if (!dryRun) {
      showMessage(`Listo: se importaron ${response.imported} socios.`, "success");
      resultBox.innerHTML = "";
      mappingBox.innerHTML = "";
      fileInput.value = "";
      file = null;
      onImported?.();
      return;
    }
    renderResult(response);
  }

  function renderResult(response) {
    const { summary } = response;
    // Errores y avisos primero: es lo que el admin tiene que revisar.
    const rank = (row) => (row.status === "error" ? 0 : row.messages.length ? 1 : 2);
    const rows = [...response.rows].sort((a, b) => rank(a) - rank(b) || a.row - b.row);
    const shown = rows.slice(0, MAX_ROWS_SHOWN);

    const tableRows = shown
      .map((row) => {
        const status = STATUS_LABELS[row.status] || STATUS_LABELS.error;
        return `
          <tr>
            <td style="${CELL}">${escapeHtml(row.row)}</td>
            <td style="${CELL}"><span style="padding:3px 8px; border-radius:999px; white-space:nowrap; background:${status.bg}; color:${status.color}; font-weight:700;">${status.text}</span></td>
            <td style="${CELL}">${escapeHtml(row.name || "-")}</td>
            <td style="${CELL}">${escapeHtml(row.dni || "-")}</td>
            <td style="${CELL}">${escapeHtml(row.email || "-")}</td>
            <td style="${CELL} color:var(--text-muted);">${row.messages.map((m) => escapeHtml(m)).join("<br>")}</td>
          </tr>`;
      })
      .join("");

    resultBox.innerHTML = `
      <div style="display:flex; gap:16px; flex-wrap:wrap; font-size:13px;">
        <strong style="color:var(--success);">${escapeHtml(summary.to_create)} para importar</strong>
        <span>${escapeHtml(summary.existing)} ya existen (se saltean)</span>
        <span style="color:var(--danger);">${escapeHtml(summary.errors)} con errores (no se importan)</span>
        <span style="color:var(--text-muted);">${escapeHtml(summary.warnings)} con avisos</span>
      </div>
      <div style="overflow-x:auto; margin-top:10px; max-height:360px; overflow-y:auto; background:var(--card); border-radius:8px;">
        <table style="width:100%; border-collapse:collapse;">
          <thead><tr>
            <th style="${CELL}">Fila</th><th style="${CELL}">Estado</th><th style="${CELL}">Nombre</th>
            <th style="${CELL}">DNI</th><th style="${CELL}">Email</th><th style="${CELL}">Detalle</th>
          </tr></thead>
          <tbody>${tableRows}</tbody>
        </table>
      </div>
      ${rows.length > shown.length ? `<div style="font-size:12px; color:var(--text-muted); margin-top:6px;">Se muestran ${shown.length} de ${rows.length} filas.</div>` : ""}
      <div style="margin-top:14px; display:flex; gap:10px;">
        <button type="button" data-action="confirm" ${summary.to_create ? "" : "disabled"} style="${BTN_PRIMARY}${summary.to_create ? "" : " opacity:0.5; cursor:not-allowed;"}">
          Importar ${escapeHtml(summary.to_create)} socios
        </button>
      </div>
    `;
    resultBox.querySelector('[data-action="confirm"]').addEventListener("click", (event) => runImport(false, event.currentTarget));
  }
}
