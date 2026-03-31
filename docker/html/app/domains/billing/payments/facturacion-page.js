import { apiPublicCall } from "../../../infrastructure/http/api-client.js";

let selectedPaymentMethod = "card";

async function hydrateGymSelector() {
  const gymSelect = document.getElementById("billing-gym");
  if (!gymSelect) {
    return;
  }

  gymSelect.innerHTML = '<option value="">Cargando gimnasios...</option>';

  const response = await apiPublicCall("/auth/gyms");
  const gyms = response?.gyms || [];
  if (!gyms.length) {
    gymSelect.innerHTML = '<option value="">Sin gimnasios disponibles</option>';
    return;
  }

  gymSelect.innerHTML = ['<option value="">Seleccionar gimnasio</option>']
    .concat(
      gyms.map(
        (gym) => `<option value="${gym.gym_subdomain}">${gym.gym_name}${gym.gym_subdomain ? ` (${gym.gym_subdomain})` : ""}</option>`,
      ),
    )
    .join("");
}

function selectPayment(element, method) {
  document.querySelectorAll(".payment-method").forEach((item) => item.classList.remove("selected"));
  element.classList.add("selected");
  selectedPaymentMethod = method;
}

function processPayment() {
  const gymSubdomain = document.getElementById("billing-gym")?.value || "";
  if (!gymSubdomain) {
    alert("Seleccioná el gimnasio donde te querés inscribir antes de pagar.");
    return;
  }

  const button = document.getElementById("payButton");
  button.textContent = "⏳ Procesando pago...";
  button.disabled = true;

  setTimeout(() => {
    button.textContent = "✓ Redirigiendo a Mercado Pago...";

    const mercadoPago = new MercadoPago("YOUR_PUBLIC_KEY", {
      locale: "es-AR",
    });

    const cardData = {
      cardholderName: document.getElementById("cardholderName").value,
      identificationType: "CPF",
      identificationNumber: document.getElementById("docNumber").value,
      paymentMethod: selectedPaymentMethod,
    };

    mercadoPago
      .createCardToken(cardData)
      .then((_cardToken) => {
        window.location.href = "payment-success.html";
      })
      .catch((_error) => {
        alert("Error al procesar el pago. Verifica los datos de tu tarjeta.");
        button.textContent = "Pagar con Mercado Pago →";
        button.disabled = false;
      });
  }, 2000);
}

function showRenewModal() {
  alert("🎉 ¡Próximamente! Redirigiendo a Mercado Pago para renovar tu membresía con descuento.");
}

function formatCardNumber(event) {
  let value = event.target.value.replace(/\D/g, "");
  value = value.replace(/(\d{4})(?=\d)/g, "$1 ");
  event.target.value = value.substring(0, 19);
}

function formatCvv(event) {
  event.target.value = event.target.value.replace(/\D/g, "").substring(0, 4);
}

function formatExpirationDate(event) {
  let value = event.target.value.replace(/\D/g, "");
  if (value.length >= 2) {
    value = `${value.substring(0, 2)}/${value.substring(2, 4)}`;
  }
  event.target.value = value;
}

function init() {
  window.selectPayment = selectPayment;
  window.processPayment = processPayment;
  window.showRenewModal = showRenewModal;

  const cardNumberInput = document.getElementById("cardNumber");
  const cvvInput = document.getElementById("cvv");
  const expirationDateInput = document.getElementById("expirationDate");

  if (cardNumberInput) {
    cardNumberInput.addEventListener("input", formatCardNumber);
  }
  if (cvvInput) {
    cvvInput.addEventListener("input", formatCvv);
  }
  if (expirationDateInput) {
    expirationDateInput.addEventListener("input", formatExpirationDate);
  }

  hydrateGymSelector();
}

document.addEventListener("DOMContentLoaded", init);
