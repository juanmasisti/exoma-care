import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE } from '../formato.js'
import { COLOR, mesCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'

// Pregunta 1: cuántos estudios se piden por mes.
export default function EstudiosPorMes({ filtros, version }) {
  const { datos, error } = useIndicador('estudios-por-mes', filtros, version)
  return <Panel id="estudios-por-mes" titulo="Estudios solicitados por mes" datos={datos} error={error}
    descripcion="Solicitudes nuevas de cada mes, reanálisis incluidos.">
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={datos} margin={{ left: 10, right: 28 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis tick={EJE} dataKey="etiqueta" interval={0} tickFormatter={mesCorto} />
        <YAxis tick={EJE} allowDecimals={false} width={40} />
        <Tooltip formatter={(valor) => [valor, 'Estudios']} />
        <Line type="monotone" dataKey="estudios" name="Estudios" stroke={COLOR} strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 6 }} />
      </LineChart>
    </ResponsiveContainer>
  </Panel>
}
