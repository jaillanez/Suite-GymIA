export function createGymSidebarHandlers({ apiCall }) {
  async function loadGymSidebarConfig() {
    try {
      const settings = await apiCall("/gym/settings");
      if (settings) {
        if (settings.gym_name) {
          const nameParts = settings.gym_name.split(" ");
          const lastPart = nameParts[nameParts.length - 1];
          const firstParts = nameParts.slice(0, -1).join(" ");
          document.getElementById("sidebar-gym-name").textContent = firstParts || lastPart;
          document.getElementById("sidebar-gym-suffix").textContent = lastPart;
        }
        if (settings.logo_url) {
          document.getElementById("sidebar-logo").src = settings.logo_url;
        }
      }
    } catch (_error) {
      // noop: fallback visual defaults in sidebar
    }
  }

  return { loadGymSidebarConfig };
}
