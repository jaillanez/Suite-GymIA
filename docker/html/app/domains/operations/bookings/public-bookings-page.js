import { apiPublicCall } from "../../../infrastructure/http/api-client.js";

/** @typedef {import('../../../core/contracts/types.js').GymSettings} GymSettings */

let selectedClass = null;
let classesData = null;

function renderClasses() {
  const container = document.getElementById("classes-container");
  const days = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
  const today = new Date().getDay();

  let html = "";
  classesData?.classes?.forEach((dayData) => {
    const dayName = days[dayData.day];
    const isToday = dayData.day === today;

    html += `
      <div class="day-card">
        <div class="day-header" style="${isToday ? "background:var(--secondary)" : ""}">
          ${dayName}${isToday ? " (Hoy)" : ""}
        </div>
        ${dayData.classes
          .map(
            (classItem) => `
          <div class="class-item">
            <div class="class-info">
              <div class="class-time">${classItem.time}</div>
              <div class="class-details">
                <h4>${classItem.type}</h4>
                <p>${classItem.instructor} · ${classItem.duration} min</p>
                <span class="spots ${classItem.available === 0 ? "low" : classItem.available < 5 ? "low" : "available"}">
                  ${
                    classItem.available === 0
                      ? `Sin cupo · Lista de espera (${classItem.spots} total)`
                      : `${classItem.available} lugares disponibles de ${classItem.spots}`
                  }
                </span>
              </div>
            </div>
            <button class="btn-reserve ${classItem.available === 0 ? 'waitlist' : ''}" onclick="openModal('${classItem.type}', '${dayName}', '${classItem.time}', '${classItem.instructor}', ${classItem.available}, ${classItem.session_id || 'null'})">
              ${classItem.available === 0 ? "Lista de espera" : "Reservar"}
            </button>
          </div>
        `,
          )
          .join("")}
      </div>
    `;
  });

  container.innerHTML =
    html || "<p style='text-align:center; color:var(--text-muted); padding:40px;'>No hay clases programadas</p>";
}

function openModal(type, day, time, instructor, available, sessionId = null) {
  selectedClass = { type, day, time, instructor, available, sessionId };
  document.getElementById("modal-class-name").textContent = type;
  document.getElementById("modal-class-info").textContent = `${day} ${time} - ${instructor}`;
  document.getElementById("booking-form").style.display = "block";
  document.getElementById("success-message").classList.remove("show");
  document.getElementById("booking-modal").classList.add("active");
  document.getElementById("client-name").value = "";
  document.getElementById("client-email").value = "";
  document.getElementById("client-phone").value = "";
}

function closeModal() {
  document.getElementById("booking-modal").classList.remove("active");
}

async function submitBooking(event) {
  event.preventDefault();

  const payload = {
    session_id: selectedClass.sessionId,
    class_type: selectedClass.type,
    day: selectedClass.day,
    time: selectedClass.time,
    client_name: document.getElementById("client-name").value,
    client_email: document.getElementById("client-email").value,
    client_phone: document.getElementById("client-phone").value,
  };

  try {
    const result = await apiPublicCall("/gym/classes/book", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (result.success) {
      document.getElementById("booking-form").style.display = "none";
      document.getElementById("success-details").textContent = result.message;
      document.getElementById("success-message").classList.add("show");
      return;
    }

    alert(result.error || "Error al realizar la reserva");
  } catch (_error) {
    alert("Error de conexión");
  }
}

async function loadGymData() {
  try {
    const pathParts = window.location.pathname.split("/").filter((part) => part);
    const subdomain = pathParts[0] || "fitcenter";

    const settings = await apiPublicCall(`/gym/public/${subdomain}`);
    document.getElementById("gym-name").textContent = settings.gym_name || "Mi Gimnasio";
    document.getElementById("footer-gym-name").textContent = settings.gym_name || "Mi Gimnasio";
    document.getElementById("gym-contact").textContent = `${settings.address || ""} | ${settings.phone || ""}`.replace(
      " | ",
      "",
    );

    if (settings.logo_url) {
      document.getElementById("gym-logo").src = settings.logo_url;
      document.getElementById("gym-logo").style.display = "block";
    }

    if (settings.primary_color) {
      document.documentElement.style.setProperty("--primary", settings.primary_color);
    }
    if (settings.secondary_color) {
      document.documentElement.style.setProperty("--secondary", settings.secondary_color);
    }

    classesData = await apiPublicCall("/gym/classes");
    renderClasses();
  } catch (_error) {
    document.getElementById("classes-container").innerHTML =
      "<p style='text-align:center; color:red; padding:40px;'>Error al cargar datos del gimnasio</p>";
  }
}

function init() {
  window.openModal = openModal;
  window.closeModal = closeModal;
  window.submitBooking = submitBooking;
  loadGymData();
}

document.addEventListener("DOMContentLoaded", init);
