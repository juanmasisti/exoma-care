import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas } from '../formato.js'
import { useIndicador } from '../useIndicador.js'

const ETIQUETAS = { en_area_bioinformatica: 'En área', en_analisis: 'En análisis' }

export default function TiemposBioinformatica({ filtros, version }) {
  const { datos, error } = useIndicador('tiempos-bioinformaticos', filtros, version)
  const filas = (datos ?? []).map((fila) => ({ ...fila, etapa: ETIQUETAS[fila.estado] ?? fila.estado }))

  return <Panel id="tiempos-bio" titulo="Tiempos en bioinformática" datos={datos} error={error}
    descripcion="Horas promedio que un estudio pasa en el área bioinformática y en análisis.">
    <ResponsiveContainer width="100%" height={altoPorFilas(filas)}>
      <BarChart data={filas} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" unit=" h" />
        <YAxis tick={EJE} type="category" dataKey="etapa" width={170} interval={0} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${valor} h promedio (${payload.tramos} tramos)`, 'Tiempo']} />
        <Bar dataKey="promedio_horas" fill="#059669" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </Panel>
}
