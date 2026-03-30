/** @typedef {import('../../../core/contracts/types.js').InvoiceEntry} InvoiceEntry */
/** @typedef {import('../../../core/contracts/types.js').UserProfile} UserProfile */

export function createBillingSectionHandlers({ apiCall, formatDate }) {
  async function loadFacturacion() {
    const user = await apiCall('/auth/me');
    const invoices = await apiCall('/invoices');

    const planContainer = document.getElementById('facturacion-plan');
    if (user) {
      const statusColor = user.plan_status === 'active' ? 'var(--success)' : 'var(--danger)';
      const statusText = user.plan_status === 'active' ? '✓ Activo' : '⏳ Inactivo';
      planContainer.innerHTML = `
        <div style="background:linear-gradient(135deg, var(--teal-dark), var(--bg3)); border:1px solid var(--teal); border-radius:12px; padding:20px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
            <span style="color:${statusColor}; font-size:12px; font-weight:700; letter-spacing:1px;">${statusText}</span>
            <span style="font-size:20px;">💳</span>
          </div>
          <div style="font-family:'Barlow Condensed',sans-serif; font-size:24px; font-weight:800; text-transform:uppercase;">${user.plan || 'Sin plan'}</div>
          <div style="color:var(--text-muted); font-size:13px; margin-top:8px;">Vence: ${user.plan_end_date ? formatDate(user.plan_end_date) : 'No definido'}</div>
        </div>
        <div style="margin-top:16px;">
          <button style="width:100%; padding:10px; background:linear-gradient(135deg, var(--teal), var(--orange)); border:none; border-radius:8px; color:#fff; font-weight:600; cursor:pointer;">Renovar Membresía →</button>
        </div>
      `;
    }

    const metodosContainer = document.getElementById('facturacion-metodos');
    metodosContainer.innerHTML = `
      <div style="padding:16px; background:var(--bg3); border-radius:12px; display:flex; align-items:center; gap:12px; margin-bottom:12px;">
        <span style="font-size:28px;">💳</span>
        <div style="flex:1;">
          <div style="font-weight:600;">•••• •••• •••• 4242</div>
          <div style="font-size:12px; color:var(--text-muted);">Visa · Expira 12/27</div>
        </div>
        <span style="background:rgba(78,205,196,0.15); color:var(--success); padding:4px 10px; border-radius:20px; font-size:11px; font-weight:700;">Principal</span>
      </div>
      <div style="padding:16px; background:var(--bg3); border-radius:12px; display:flex; align-items:center; gap:12px;">
        <span style="font-size:28px;">🏦</span>
        <div style="flex:1;">
          <div style="font-weight:600;">Mercado Pago</div>
          <div style="font-size:12px; color:var(--text-muted);">Saldo disponible</div>
        </div>
      </div>
      <button style="width:100%; margin-top:12px; padding:10px; background:transparent; border:1px solid var(--border); border-radius:8px; color:var(--text); cursor:pointer;">+ Agregar método de pago</button>
    `;

    const facturasContainer = document.getElementById('facturacion-facturas');
    if (invoices?.invoices?.length) {
      facturasContainer.innerHTML = `
        <table style="width:100%; border-collapse:collapse;">
          <thead>
            <tr style="border-bottom:1px solid var(--border);">
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Factura</th>
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Fecha</th>
              <th style="text-align:left; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Descripción</th>
              <th style="text-align:right; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Monto</th>
              <th style="text-align:center; padding:12px 8px; font-size:11px; color:var(--text-muted); text-transform:uppercase;">Estado</th>
            </tr>
          </thead>
          <tbody>
            ${invoices.invoices
              .map(
                (inv) => `
              <tr style="border-bottom:1px solid var(--border);">
                <td style="padding:12px 8px; font-size:13px;">${inv.invoice_number || '#' + inv.id}</td>
                <td style="padding:12px 8px; font-size:13px;">${formatDate(inv.date)}</td>
                <td style="padding:12px 8px; font-size:13px;">${inv.description || '-'}</td>
                <td style="padding:12px 8px; font-size:13px; text-align:right; color:var(--orange-light); font-weight:600;">$${(inv.amount || 0).toLocaleString()}</td>
                <td style="padding:12px 8px; text-align:center;">
                  <span style="background:${inv.status === 'paid' ? 'rgba(78,205,196,0.15)' : 'rgba(230,138,0,0.15)'}; color:${inv.status === 'paid' ? 'var(--success)' : 'var(--orange-light)'}; padding:4px 10px; border-radius:20px; font-size:11px; font-weight:700;">${inv.status === 'paid' ? 'Pagado' : 'Pendiente'}</span>
                </td>
              </tr>
            `,
              )
              .join('')}
          </tbody>
        </table>
      `;
    } else {
      facturasContainer.innerHTML = '<p style="color:var(--text-muted);">No hay facturas registradas</p>';
    }
  }

  return { loadFacturacion };
}
