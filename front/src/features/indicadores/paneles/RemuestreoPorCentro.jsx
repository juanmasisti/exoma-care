import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { errorMessage } from '../../../services/api.js'
import { getRemuestreoPorCentro } from '../api.js'

// Todos los centros se llaman "Centro de extracción ...": en el eje sobra.
const nombreCorto = (nombre) => nombre.replace(/^Centro de extracción /, '')

export default function RemuestreoPorCentro() {
  const [filas, setFilas] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getRemuestreoPorCentro().then(setFilas).catch((falla) => setError(errorMessage(falla)))
  }, [])

  if (error) return <p role="alert">{error}</p>
  if (!filas) return <p>Cargando…</p>
  if (!filas.length) return <p>Todavía no hay muestras cargadas en el warehouse.</p>

  return <section aria-labelledby="remuestreo-titulo">
    <h2 id="remuestreo-titulo">Remuestreo por centro</h2>
    <p>Porcentaje de muestras descartadas sobre el total extraído en cada centro.</p>
    {/* 36 px por centro para que los nombres no se pisen. */}
    <ResponsiveContainer width="100%" height={Math.max(200, filas.length * 36 + 60)}>
      <BarChart data={filas} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis type="number" unit="%" domain={[0, 100]} tick={{ fontSize: 12 }} />
        <YAxis type="category" dataKey="nombre" width={170} interval={0} tick={{ fontSize: 12 }} tickFormatter={nombreCorto} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${valor}% (${payload.descartadas} de ${payload.total})`, 'Remuestreo']} />
        <Bar dataKey="porcentaje" fill="#2563eb" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </section>
}
