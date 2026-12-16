/**
 * Marca del producto: el único lugar donde está el nombre que ve la gente.
 * Los HTML traen el mismo texto como valor inicial (para que no parpadee) y applyBrand lo
 * reemplaza con estos valores en los elementos marcados con data-brand="<clave>".
 * Los nombres internos (rutas /api/gymia, claves de localStorage, contenedores) no cambian.
 */
export const BRAND = Object.freeze({
  appName: 'Alma',
  assistantName: 'Alma',
  tagline: 'Bienestar en movimiento',
  domain: 'alma.net.ar',
  isologo: '/assets/brand/alma-isologo.svg',
  isotipo: '/assets/brand/alma-isotipo.svg',
});

/** Completa los textos marcados con data-brand y el título de la pestaña. */
export function applyBrand(root = document) {
  root.querySelectorAll('[data-brand]').forEach((el) => {
    const value = BRAND[el.dataset.brand];
    if (value) el.textContent = value;
  });
  root.querySelectorAll('[data-brand-placeholder]').forEach((el) => {
    el.placeholder = `Preguntale a ${BRAND.assistantName}...`;
  });
  if (root === document && document.title.includes('Alma')) {
    document.title = document.title.replace('Alma', BRAND.appName);
  }
}
