import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas } from '../formato.js'
import { useIndicador } from '../useIndicador.js'

const dias = (valor) => `${valor.toLocaleString('es-AR', { maximumFractionDigits: 1 })} días`

// Pregunta 7: ¿los casos Pompe urgentes (menores de 4 meses) llegan antes al resultado?
export default function PompeUrgente({ filtros, version }) {
  const { datos, error } = useIndicador('pompe-urgente', filtros, version)

  return <Panel id="pompe-urgente" titulo="Pompe urgente contra el resto" datos={datos} error={error}
    descripcion="Días promedio de la solicitud al resultado. Urgente: Pompe en un paciente menor de 4 meses.">
    <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
      <BarChart data={datos} layout="vertical" margin={{ left: 10, right: 16 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" unit=" d" />
        <YAxis tick={EJE} type="category" dataKey="grupo" width={170} interval={0} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${dias(valor)} (${payload.estudios} estudios)`, 'Promedio']} />
        <Bar dataKey="dias_promedio" fill="#059669" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </Panel>
}
