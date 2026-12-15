// Tiles de OpenStreetMap. Su política exige que cada pedido lleve Referer, pero el túnel de la demo responde
// con Referrer-Policy: same-origin y el navegador lo omite (OSM devuelve "Access blocked"). Por eso cada tile
// pide strict-origin-when-cross-origin: se envía solo el origen, sin ruta ni datos de la página.
export const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
export const TILE_OPTIONS = {
  maxZoom: 19,
  referrerPolicy: 'strict-origin-when-cross-origin',
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}
