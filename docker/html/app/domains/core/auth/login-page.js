import { setToken } from "../../../core/auth/session.js";
import { apiPublicCall } from "../../../infrastructure/http/api-client.js";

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

async function handleLoginSubmit(event) {
  event.preventDefault();

  const btn = document.getElementById("loginBtn");
  const errorMsg = document.getElementById("errorMsg");
  const successMsg = document.getElementById("successMsg");

  errorMsg.style.display = "none";
  successMsg.style.display = "none";
  setButtonLoading(btn, true);

  const email = document.getElementById("usuario").value;
  const password = document.getElementById("password").value;

  try {
    const data = await apiPublicCall("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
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

function showRegister() {
  const form = document.getElementById("loginForm");
  form.innerHTML = `
    <div class="input-group">
      <label for="nombre">Nombre</label>
      <input type="text" id="nombre" placeholder="Tu nombre" required>
    </div>
    <div class="input-group">
      <label for="email">Email</label>
      <input type="email" id="email" placeholder="tu@email.com" required>
    </div>
    <div class="input-group">
      <label for="pass">Contraseña</label>
      <input type="password" id="pass" placeholder="Mínimo 6 caracteres" required>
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
}

async function register() {
  const nombre = document.getElementById("nombre").value;
  const email = document.getElementById("email").value;
  const password = document.getElementById("pass").value;
  const errorMsg = document.getElementById("errorMsg");
  const successMsg = document.getElementById("successMsg");

  if (password.length < 6) {
    showMessage(errorMsg, "La contraseña debe tener al menos 6 caracteres");
    return;
  }

  try {
    const data = await apiPublicCall("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: nombre, email, password }),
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
  window.register = register;

  const params = new URLSearchParams(window.location.search);
  if (params.get("mode") === "register") {
    showRegister();
  }
}

document.addEventListener("DOMContentLoaded", init);
