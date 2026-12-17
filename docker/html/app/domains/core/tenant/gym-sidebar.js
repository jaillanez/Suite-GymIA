export function createGymSidebarHandlers({ apiCall }) {
  async function loadGymSidebarConfig() {
    try {
      const settings = await apiCall("/gym/settings");
      if (settings) {
        const nameParts = (settings.gym_name || "").trim().split(/\s+/).filter(Boolean);
        if (nameParts.length) {
          // La última palabra va resaltada (naranja); con una sola palabra se muestra entera, sin duplicar.
          const lastPart = nameParts.length > 1 ? nameParts.pop() : "";
          document.getElementById("sidebar-gym-name").textContent = nameParts.join(" ");
          document.getElementById("sidebar-gym-suffix").textContent = lastPart ? ` ${lastPart}` : "";
        }
        if (settings.logo_url) {
          document.getElementById("sidebar-logo").src = settings.logo_url;
        }
        // Admin y recepción: link a la página pública de reservas del estudio.
        const siteLink = document.getElementById("view-site-link");
        if (siteLink && settings.gym_subdomain) {
          siteLink.href = `/${encodeURIComponent(settings.gym_subdomain)}`;
          siteLink.hidden = false;
        }
      }
      return settings || null;
    } catch (_error) {
      // noop: fallback visual defaults in sidebar
      return null;
    }
  }

  return { loadGymSidebarConfig };
}
