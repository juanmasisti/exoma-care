// Formatos de estudios y pagos (Tomás). Los montos llegan en centavos: se dividen por 100 acá.
const numero = (valor, decimales = 0) => valor.toLocaleString('es-AR', { maximumFractionDigits: decimales })

export const usd = (centavos) => `US$ ${numero(Math.round((centavos ?? 0) / 100))}`
export const ars = (centavos) => `$ ${numero(Math.round((centavos ?? 0) / 100))}`
// Ejes: miles con "k" para que no se pisen los números.
export const usdCorto = (centavos) => {
  const valor = (centavos ?? 0) / 100
  return valor >= 1000 ? `US$ ${numero(valor / 1000, 1)}k` : `US$ ${numero(valor)}`
}
export const arsCorto = (centavos) => {
  const valor = (centavos ?? 0) / 100
  return valor >= 1e6 ? `$ ${numero(valor / 1e6, 1)} M` : valor >= 1000 ? `$ ${numero(valor / 1000)}k` : `$ ${numero(valor)}`
}
export const dias = (valor) => valor === null || valor === undefined ? '—' : `${numero(valor, 1)} días`
export const horasODias = (horas) => horas === null || horas === undefined ? '—'
  : horas >= 48 ? `${numero(horas / 24, 1)} días` : `${numero(horas, 1)} h`

// Paleta validada (CVD y contraste sobre blanco): el azul de los paneles de logística y un ámbar para la segunda serie.
export const COLOR = '#2563eb'
export const COLOR_2 = '#d97706'

// "jun 2026" -> "jun '26": los meses entran todos en el eje.
export const mesCorto = (etiqueta) => String(etiqueta).replace(/ 20(\d\d)$/, " '$1")
// Las leyendas van en el color del texto; el cuadradito de color ya dice qué serie es.
export const leyenda = (valor) => <span style={{ color: '#334155' }}>{valor}</span>
export const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`
