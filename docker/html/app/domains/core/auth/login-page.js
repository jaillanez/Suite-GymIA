import { setToken } from "../../../core/auth/session.js";
import { applyBrand } from "../../../core/brand.js";
import { apiPublicCall } from "../../../infrastructure/http/api-client.js";
import { escapeHtml } from "../../../core/security/html.js";
import { hasPasskeyHere, loginWithPasskey } from "../../../infrastructure/auth/passkeys.js";

function getPostAuthRedirect() {
  const params = new URLSearchParams(window.location.search);
  return params.get("next") || "Menu.html";
}

function setButtonLoading(button, isLoading) {
  if (isLoading) {
    button.classList.add("loading");
    button.innerHTML = "<span>INGRESANDO...</span>";
    return;
  }

  button.classList.remove("loading");
  button.innerHTML = "<span>INGRESAR</span><span class='arrow'>→</span>";
}

function showMessage(element, text) {
  element.textContent = text;
  element.style.display = "block";
}

function getPreferredGymSubdomain() {
  const params = new URLSearchParams(window.location.search);
  const nextPath = params.get("next") || "";

  const parseFirstSegment = (pathValue) => {
    if (!pathValue) {
      return "";
    }
    try {
      const pathname = new URL(pathValue, window.location.origin).pathname;
      const segments = pathname.split("/").filter(Boolean);
      if (!segments.length) {
        return "";
      }
      const first = segments[0].toLowerCase();
      if (["index.html", "menu.html", "reservas", "facturacion", "facturacion.html"].includes(first)) {
        return "";
      }
      return first;
    } catch (_error) {
      return "";
    }
  };

  const fromNext = parseFirstSegment(nextPath);
  if (fromNext) {
    return fromNext;
  }

  return parseFirstSegment(window.location.pathname);
}

async function hydrateGymSelect() {
  const select = document.getElementById("register-gym");
  if (!select) {
    return;
  }

  select.innerHTML = '<option value="">Cargando gimnasios...</option>';

  const response = await apiPublicCall("/auth/gyms");
  const gyms = response?.gyms || [];

  if (!gyms.length) {
    select.innerHTML = '<option value="">Sin gimnasios disponibles</option>';
    return;
  }

  select.innerHTML = ['<option value="">Seleccionar gimnasio</option>']
    .concat(
      gyms.map(
        (gym) => `<option value="${escapeHtml(gym.gym_subdomain)}">${escapeHtml(gym.gym_name)}${gym.gym_subdomain ? ` (${escapeHtml(gym.gym_subdomain)})` : ""}</option>`,
      ),
    )
    .join("");

  const preferredSubdomain = getPreferredGymSubdomain();
  if (preferredSubdomain) {
    const option = Array.from(select.options).find((item) => item.value === preferredSubdomain);
    if (option) {
      select.value = preferredSubdomain;
    }
  }
}

async function handleLoginSubmit(event) {
  event.preventDefault();

  const btn = document.getElementById("loginBtn");
  const errorMsg = document.getElementById("errorMsg");
  const successMsg = document.getElementById("successMsg");

  errorMsg.style.display = "none";
  successMsg.style.display = "none";
  setButtonLoading(btn, true);

  const identifier = document.getElementById("usuario").value.trim();
  const password = document.getElementById("password").value;
  // Viniendo de la página de un gimnasio, el DNI se busca en ese gimnasio.
  const subdomain = getPreferredGymSubdomain();

  try {
    const data = await apiPublicCall("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ identifier, password, subdomain }),
    });

    if (data?.success && data?.token) {
      setToken(data.token);
      showMessage(successMsg, "✓ Login exitoso");
      setTimeout(() => {
        window.location.href = getPostAuthRedirect();
      }, 500);
      return;
    }

    showMessage(errorMsg, data.error || "Credenciales inválidas");
    setButtonLoading(btn, false);
  } catch (_error) {
    showMessage(errorMsg, "Error de conexión. Verifica que el servidor esté corriendo.");
    setButtonLoading(btn, false);
  }
}

function forgotPassword() {
  const errorMsg = document.getElementById("errorMsg");
  const successMsg = document.getElementById("successMsg");
  errorMsg.style.display = "none";
  showMessage(successMsg, "Pedile una contraseña nueva al gimnasio: la cargan desde tu ficha.");
}

function showRegister() {
  const form = document.getElementById("loginForm");
  form.innerHTML = `
    <div class="input-group">
      <label for="nombre">Nombre</label>
      <input type="text" id="nombre" placeholder="Tu nombre" autocomplete="given-name" required>
    </div>
    <div class="input-group">
      <label for="apellido">Apellido</label>
      <input type="text" id="apellido" placeholder="Tu apellido" autocomplete="family-name">
    </div>
    <div class="input-group">
      <label for="email">Email</label>
      <input type="email" id="email" placeholder="tu@email.com" required>
    </div>
    <div class="input-group">
      <label for="pass">Contraseña</label>
      <input type="password" id="pass" placeholder="Mínimo 6 caracteres" required>
    </div>
    <div class="input-group">
      <label for="celular">Celular (opcional)</label>
      <input type="tel" id="celular" placeholder="264 471-4106" autocomplete="tel" inputmode="tel">
    </div>
    <div class="input-group">
      <label for="cumple">Fecha de cumpleaños (opcional)</label>
      <input type="date" id="cumple" autocomplete="bday" max="${new Date().toISOString().slice(0, 10)}">
      <small style="display:block; margin-top:4px; font-size:12px; opacity:0.75;">Para que el estudio te salude en tu día 🎂</small>
    </div>
    <div class="input-group">
      <label for="register-gym">Gimnasio</label>
      <select id="register-gym" required>
        <option value="">Seleccionar gimnasio</option>
      </select>
    </div>
    <div id="errorMsg" class="error-msg"></div>
    <div id="successMsg" class="success-msg"></div>
    <button type="button" class="btn-ingresar" onclick="register()">
      <span>CREAR CUENTA</span>
      <span class="arrow">→</span>
    </button>
    <div class="footer-links">
      <a href="#" onclick="location.reload()">Volver al login</a>
    </div>
  `;

  hydrateGymSelect();
}

async function register() {
  const nombre = document.getElementById("nombre").value;
  const apellido = document.getElementById("apellido")?.value.trim() || "";
  const celular = document.getElementById("celular")?.value.trim() || "";
  const cumple = document.getElementById("cumple")?.value || "";
  const email = document.getElementById("email").value;
  const password = document.getElementById("pass").value;
  const gymSubdomain = document.getElementById("register-gym")?.value || "";
  const errorMsg = document.getElementById("errorMsg");
  const successMsg = document.getElementById("successMsg");

  if (password.length < 6) {
    showMessage(errorMsg, "La contraseña debe tener al menos 6 caracteres");
    return;
  }

  if (!gymSubdomain) {
    showMessage(errorMsg, "Seleccioná un gimnasio para registrarte");
    return;
  }

  try {
    const data = await apiPublicCall("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: nombre, last_name: apellido, email, password, gym_subdomain: gymSubdomain,
        phone: celular, birth_date: cumple,
      }),
    });

    if (data?.success) {
      setToken(data.token);
      showMessage(successMsg, "✓ Cuenta creada. Redirigiendo...");
      setTimeout(() => {
        window.location.href = getPostAuthRedirect();
      }, 1000);
      return;
    }

    showMessage(errorMsg, data?.error || "Error al crear cuenta");
  } catch (_error) {
    showMessage(errorMsg, "Error de conexión");
  }
}

function init() {
  const form = document.getElementById("loginForm");
  if (!form) {
    return;
  }

  form.addEventListener("submit", handleLoginSubmit);
  window.showRegister = showRegister;
  window.forgotPassword = forgotPassword;
  window.register = register;

  const params = new URLSearchParams(window.location.search);
  if (params.get("mode") === "register") {
    showRegister();
  }
}

function setupPasswordToggle() {
  const button = document.getElementById("togglePassword");
  const input = document.getElementById("password");
  if (!button || !input) return;
  button.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
    input.focus();
  });
}

/**
 * «Ingresar con huella»: solo aparece si ya se activó en este celular o compu. Al abrir la pantalla se pide la
 * huella de una; si la persona la cancela (o el navegador exige tocar algo antes), queda el botón.
 */
function setupPasskeyLogin() {
  const button = document.getElementById("passkeyBtn");
  if (!button || !hasPasskeyHere()) return;
  button.hidden = false;

  const tryPasskey = async (automatic) => {
    const errorMsg = document.getElementById("errorMsg");
    const successMsg = document.getElementById("successMsg");
    errorMsg.style.display = "none";
    button.disabled = true;
    const result = await loginWithPasskey().catch(() => ({ error: "No se pudo entrar con la huella" }));
    button.disabled = false;
    if (result.token) {
      setToken(result.token);
      showMessage(successMsg, "✓ Listo");
      window.location.href = getPostAuthRedirect();
      return;
    }
    if (result.error) showMessage(errorMsg, result.error);
    // Canceló o el celular no encontró la huella (por ejemplo, la borró del teléfono). Al abrir la pantalla
    // no se muestra nada: la persona puede tocar el botón o escribir su clave.
    if (result.cancelled && !automatic) {
      showMessage(errorMsg, "No se usó la huella. Probá de nuevo o entrá con tu usuario y contraseña.");
    }
    if (!hasPasskeyHere()) button.hidden = true;
  };

  button.addEventListener("click", () => tryPasskey(false));
  // Registro de cuenta nueva o «olvidé mi clave»: ahí no se pide la huella sola.
  const params = new URLSearchParams(window.location.search);
  if (params.get("mode") !== "register") tryPasskey(true);
}

document.addEventListener("DOMContentLoaded", () => {
  applyBrand();
  setupPasswordToggle();
  setupPasskeyLogin();
  init();
});
