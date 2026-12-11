import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas } from '../formato.js'
import { useIndicador } from '../useIndicador.js'

export default function ResultadosPorPatologia({ filtros, version }) {
  const { datos, error } = useIndicador('resultados-por-patologia', filtros, version)

  return <Panel id="resultados" titulo="Resultados por patología" datos={datos} error={error}
    descripcion="Porcentaje de estudios con resultado positivo sobre los que ya tienen resultado.">
    <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
      <BarChart data={datos} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" unit="%" domain={[0, 100]} />
        <YAxis tick={EJE} type="category" dataKey="patologia" width={170} interval={0} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${valor}% (${payload.positivos} positivos de ${payload.con_resultado})`, 'Positivos']} />
        <Bar dataKey="porcentaje" fill="#7c3aed" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </Panel>
}
