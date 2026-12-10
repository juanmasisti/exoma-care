import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas, nombreCorto } from '../formato.js'
import { useIndicador } from '../useIndicador.js'

export default function RemuestreoPorCentro({ filtros, version }) {
  const { datos, error } = useIndicador('remuestreo-por-centro', filtros, version)

  return <Panel id="remuestreo" titulo="Remuestreo por centro" datos={datos} error={error}
    descripcion="Porcentaje de muestras descartadas sobre el total extraído en cada centro.">
    <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
      <BarChart data={datos} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" unit="%" domain={[0, 100]} />
        <YAxis tick={EJE} type="category" dataKey="nombre" width={170} interval={0} tickFormatter={nombreCorto} />
        <Tooltip formatter={(valor, _nombre, { payload }) => [`${valor}% (${payload.descartadas} de ${payload.total})`, 'Remuestreo']} />
        <Bar dataKey="porcentaje" fill="#2563eb" radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  </Panel>
}
