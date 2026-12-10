import { useIndicador } from './useIndicador.js'

// Cada área suma su número: [campo del /resumen, título, cómo mostrarlo].
const TARJETAS = [
  ['muestras', 'Muestras extraídas', (valor) => valor],
  ['tasa_remuestreo', 'Tasa de remuestreo', (valor) => `${valor}%`],
]

export default function Tarjetas({ filtros, version }) {
  const { datos } = useIndicador('resumen', filtros, version)

  return <div className="ind-tarjetas">
    {TARJETAS.map(([campo, titulo, formato]) => <div key={campo} className="est-card ind-tarjeta">
      <span>{titulo}</span>
      <strong>{datos && datos[campo] !== undefined ? formato(datos[campo]) : '—'}</strong>
    </div>)}
  </div>
}
