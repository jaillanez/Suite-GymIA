import { APP_EVENTS } from '../../../core/events/event-types.js';

export function createGymConfigSectionHandlers({ apiCall, apiBasePath = '/api', getToken, eventBus }) {
  let selectedLogoFile = null;
  let gymConfigInitialized = false;

  function handleLogoUpload(input) {
    const file = input.files[0];
    if (file) {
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
    navigator.clipboard.writeText(url);
    alert(`URL copiada al portapapeles:\n${url}`);
  }

  async function loadGymConfig() {
    const data = await apiCall('/gym/settings');
    if (data && !data.error) {
      document.getElementById('gym-name').value = data.gym_name || '';
      document.getElementById('gym-subdomain').value = data.gym_subdomain || '';
      document.getElementById('gym-address').value = data.address || '';
      document.getElementById('gym-phone').value = data.phone || '';
      document.getElementById('gym-email').value = data.email || '';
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

        if (selectedLogoFile) {
          const formData = new FormData();
          formData.append('file', selectedLogoFile);

          const headers = { Authorization: `Bearer ${getToken()}` };
          const response = await fetch(`${apiBasePath}/gym/logo`, {
            method: 'POST',
            headers,
            body: formData,
          });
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
            mensaje.textContent = '✗ Error al guardar configuración.';
            mensaje.style.color = 'var(--danger)';
          }
        } else {
          mensaje.textContent = `✗ Error al subir logo: ${result?.error || 'Intenta de nuevo.'}`;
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
