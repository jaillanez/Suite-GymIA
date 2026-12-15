import { APP_EVENTS } from '../../../core/events/event-types.js';
import { createBranchesSectionHandlers } from './branches-section.js';
import { createWhatsappSettingsHandlers } from './whatsapp-settings.js';

export function createGymConfigSectionHandlers({ apiCall, apiBasePath = '/api', getToken, eventBus }) {
  const MAX_LOGO_SIZE_BYTES = 5 * 1024 * 1024;
  const { loadBranches } = createBranchesSectionHandlers({ apiCall });
  const { loadWhatsappSettings } = createWhatsappSettingsHandlers({ apiCall });
  let selectedLogoFile = null;
  let gymConfigInitialized = false;

  function handleLogoUpload(input) {
    const file = input.files[0];
    if (file) {
      if (file.size > MAX_LOGO_SIZE_BYTES) {
        const message = document.getElementById('gym-config-mensaje');
        if (message) {
          message.style.display = 'block';
          message.textContent = '✗ El logo supera el tamaño máximo permitido (5 MB).';
          message.style.color = 'var(--danger)';
        }
        input.value = '';
        return;
      }

      selectedLogoFile = file;
      const preview = document.getElementById('logo-preview');
      const previewImg = document.getElementById('logo-preview-img');
      const previewName = document.getElementById('logo-preview-name');

      previewImg.src = URL.createObjectURL(file);
      previewName.textContent = file.name;
      preview.style.display = 'block';
    }
  }

  function copyBookingUrl() {
    const url = document.getElementById('booking-url').textContent;

    const fallbackCopy = () => {
      const textarea = document.createElement('textarea');
      textarea.value = url;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();

      let copied = false;
      try {
        copied = document.execCommand('copy');
      } catch (_error) {
        copied = false;
      }

      document.body.removeChild(textarea);

      if (copied) {
        alert(`URL copiada al portapapeles:\n${url}`);
      } else {
        alert(`No se pudo copiar automaticamente. Copia esta URL:\n${url}`);
      }
    };

    if (window.isSecureContext && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(url)
        .then(() => {
          alert(`URL copiada al portapapeles:\n${url}`);
        })
        .catch(() => {
          fallbackCopy();
        });
      return;
    }

    fallbackCopy();
  }

  async function loadGymConfig() {
    loadBranches();
    loadWhatsappSettings();
    const data = await apiCall('/gym/settings');
    if (data && !data.error) {
      document.getElementById('gym-name').value = data.gym_name || '';
      document.getElementById('gym-subdomain').value = data.gym_subdomain || '';
      document.getElementById('gym-address').value = data.address || '';
      document.getElementById('gym-phone').value = data.phone || '';
      document.getElementById('gym-email').value = data.email || '';
      document.getElementById('cancel-without-penalty-hours').value = data.cancel_without_penalty_hours ?? 1;
      document.getElementById('members-can-use-all-branches').checked = Boolean(data.members_can_use_all_branches);
      document.getElementById('cash-per-branch').checked = Boolean(data.cash_per_branch);
      document.getElementById('gym-logo').value = data.logo_url || '';
      document.getElementById('booking-url').textContent = `${window.location.origin}/${data.gym_subdomain || 'gym'}`;

      if (data.logo_url) {
        document.getElementById('sidebar-logo').src = data.logo_url;
      }
    }

    if (!gymConfigInitialized) {
      gymConfigInitialized = true;
      document.getElementById('gym-config-form').addEventListener('submit', async (event) => {
        event.preventDefault();
        const mensaje = document.getElementById('gym-config-mensaje');
        mensaje.style.display = 'block';
        mensaje.textContent = '⏳ Guardando...';
        mensaje.style.color = 'var(--text-muted)';

        let result;

        try {
          if (selectedLogoFile) {
            const formData = new FormData();
            formData.append('file', selectedLogoFile);

            const headers = { Authorization: `Bearer ${getToken()}` };
            const response = await fetch(`${apiBasePath}/gym/logo`, {
              method: 'POST',
              headers,
              body: formData,
            });

            if (response.status === 413) {
              mensaje.textContent = '✗ El archivo es demasiado grande para el servidor.';
              mensaje.style.color = 'var(--danger)';
              return;
            }

            if (!response.ok) {
              const uploadError = await response.json().catch(() => ({}));
              mensaje.textContent = `✗ Error al subir logo: ${uploadError?.error || 'Intenta de nuevo.'}`;
              mensaje.style.color = 'var(--danger)';
              return;
            }

            result = await response.json();

            if (result?.success) {
              document.getElementById('gym-logo').value = result.logo_url;
              selectedLogoFile = null;
            }
          }

          if (result?.success || !selectedLogoFile) {
            const settingsResult = await apiCall('/gym/settings', {
              method: 'PUT',
              body: JSON.stringify({
                gym_name: document.getElementById('gym-name').value,
                gym_subdomain: document.getElementById('gym-subdomain').value,
                address: document.getElementById('gym-address').value,
                phone: document.getElementById('gym-phone').value,
                email: document.getElementById('gym-email').value,
                cancel_without_penalty_hours: Number(document.getElementById('cancel-without-penalty-hours').value || 1),
                members_can_use_all_branches: document.getElementById('members-can-use-all-branches').checked,
                cash_per_branch: document.getElementById('cash-per-branch').checked,
                logo_url: document.getElementById('gym-logo').value,
              }),
            });

            if (settingsResult?.success) {
              mensaje.textContent = '✓ Configuración guardada correctamente';
              mensaje.style.color = 'var(--success)';
              document.getElementById('booking-url').textContent = `${window.location.origin}/${document.getElementById('gym-subdomain').value}`;
              selectedLogoFile = null;
              document.getElementById('logo-preview').style.display = 'none';
              eventBus?.emit(APP_EVENTS.TENANT_CONFIG_UPDATED, { source: 'gym-config-section' });
              setTimeout(() => {
                mensaje.style.display = 'none';
              }, 3000);
            } else {
              mensaje.textContent = settingsResult?.error || '✗ Error al guardar configuración.';
              mensaje.style.color = 'var(--danger)';
            }
          } else {
            mensaje.textContent = `✗ Error al subir logo: ${result?.error || 'Intenta de nuevo.'}`;
            mensaje.style.color = 'var(--danger)';
          }
        } catch (_error) {
          mensaje.textContent = '✗ No se pudo guardar. Revisá conexión e intentá de nuevo.';
          mensaje.style.color = 'var(--danger)';
        }
      });
    }
  }

  return {
    handleLogoUpload,
    copyBookingUrl,
    loadGymConfig,
  };
}
