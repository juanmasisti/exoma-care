import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE } from '../formato.js'
import { COLOR, dias, mesCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'

// Pregunta 6: cuánto tarda un estudio de punta a punta, según el mes en que se pidió.
export default function DuracionPorMes({ filtros, version }) {
  const { datos, error } = useIndicador('duracion-por-mes', filtros, version)
  return <Panel id="duracion-por-mes" titulo="Duración de punta a punta" datos={datos} error={error}
    descripcion="Días promedio de la solicitud al resultado disponible, por mes de solicitud. Solo estudios con resultado.">
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={datos} margin={{ left: 10, right: 28 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis tick={EJE} dataKey="etiqueta" interval={0} tickFormatter={mesCorto} />
        <YAxis tick={EJE} unit=" d" width={50} />
        <Tooltip formatter={(valor, _n, { payload }) => [`${dias(valor)} (${payload.estudios} estudios)`, 'Promedio']} />
        <Line type="monotone" dataKey="dias_promedio" stroke={COLOR} strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 6 }} />
      </LineChart>
    </ResponsiveContainer>
  </Panel>
}
