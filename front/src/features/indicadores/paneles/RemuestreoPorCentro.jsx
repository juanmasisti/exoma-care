import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { errorMessage } from '../../../services/api.js'
import { getRemuestreoPorCentro } from '../api.js'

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
    <ResponsiveContainer width="100%" height={320}>
      <BarChart data={filas} layout="vertical" margin={{ left: 40 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis type="number" unit="%" domain={[0, 100]} />
        <YAxis type="category" dataKey="nombre" width={160} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${valor}% (${payload.descartadas} de ${payload.total})`, 'Remuestreo']} />
        <Bar dataKey="porcentaje" fill="#2563eb" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </section>
}
