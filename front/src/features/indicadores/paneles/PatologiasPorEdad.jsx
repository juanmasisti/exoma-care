import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE } from '../formato.js'
import { leyenda, plural } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { RANGOS } from './rangosEdad.js'

// Pregunta 4: qué patologías se piden más según el rango de edad. Barras agrupadas: una por rango.
export default function PatologiasPorEdad({ filtros, version }) {
  const { datos, error } = useIndicador('patologias-por-edad', filtros, version)
  // Solo los rangos con algún estudio, para no llenar el gráfico de barras vacías.
  const rangos = RANGOS.filter(([campo]) => datos?.some((fila) => fila[campo] > 0))
  return <Panel id="patologias-por-edad" titulo="Patologías por rango de edad" datos={datos} error={error}
    descripcion="Estudios por patología (las 8 más pedidas) y edad del paciente al solicitarlos. Un estudio con varias patologías cuenta en cada una.">
    <ResponsiveContainer width="100%" height={300}>
      <BarChart data={datos} margin={{ left: 10, right: 16 }} barGap={2}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis tick={EJE} dataKey="nombre" interval={0} />
        <YAxis tick={EJE} allowDecimals={false} width={40} />
        <Tooltip formatter={(valor, nombre) => [plural(valor, 'estudio', 'estudios'), nombre]} />
        <Legend formatter={leyenda} />
        {rangos.map(([campo, nombre, color]) => <Bar key={campo} dataKey={campo} name={nombre} fill={color}
          radius={[4, 4, 0, 0]} />)}
      </BarChart>
    </ResponsiveContainer>
    <p className="ind-nota">{datos?.map((fila) => `${fila.nombre}: ${plural(fila.total, 'estudio', 'estudios')}`).join(' · ')}</p>
  </Panel>
}
