// Todos los centros se llaman "Centro de extracción ...": en el eje sobra.
export const nombreCorto = (nombre) => nombre.replace(/^Centro de extracción /, '')

export const EJE = { fontSize: 12 }

// Barras acostadas: 36 px por fila, así no se pisan los nombres.
export const altoPorFilas = (filas) => Math.max(200, filas.length * 36 + 60)
