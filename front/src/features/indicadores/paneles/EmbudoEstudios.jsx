import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas } from '../formato.js'
import { COLOR } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'

// Pregunta 3: de los solicitados, cuántos llegan a cada etapa. Barras ordenadas = embudo.
export default function EmbudoEstudios({ filtros, version }) {
  const { datos, error } = useIndicador('embudo-estudios', filtros, version)
  return <Panel id="embudo-estudios" titulo="Embudo de estudios" datos={datos} error={error}
    descripcion="Estudios que llegaron a cada etapa (o más lejos), sobre el total solicitado. Sin reanálisis.">
    <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
      <BarChart data={datos} layout="vertical" margin={{ left: 10, right: 56 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" allowDecimals={false} />
        <YAxis tick={EJE} type="category" dataKey="nombre" width={170} interval={0} />
        <Tooltip formatter={(valor, _n, { payload }) => [`${valor} (${payload.porcentaje}%)`, 'Estudios']} />
        <Bar dataKey="estudios" fill={COLOR} radius={[0, 4, 4, 0]}>
          <LabelList dataKey="porcentaje" position="right" formatter={(valor) => `${valor}%`} style={{ fontSize: 12, fill: '#334155' }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  </Panel>
}
