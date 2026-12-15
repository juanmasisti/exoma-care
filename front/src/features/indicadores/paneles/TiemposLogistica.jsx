import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import Panel from '../Panel.jsx'
import { EJE, altoPorFilas } from '../formato.js'
import { COLOR, COLOR_2, horasODias, plural } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'

// Pregunta 5 (logística): cuánto tarda cada tramo, de pago a envío, y cuál es el cuello de botella.
export default function TiemposLogistica({ filtros, version }) {
  const { datos, error } = useIndicador('tiempos-logisticos', filtros, version)
  const cuello = datos?.find((fila) => fila.cuello_de_botella)
  return <Panel id="tiempos-logistica" titulo="Tiempos en logística" datos={datos} error={error}
    descripcion="Horas promedio de cada tramo, de pago a envío al laboratorio; en ámbar, el más lento. Solo tramos terminados.">
    <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
      <BarChart data={datos} layout="vertical" margin={{ left: 10, right: 16 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis tick={EJE} type="number" unit=" h" allowDecimals={false} />
        <YAxis tick={EJE} type="category" dataKey="nombre" width={170} interval={0} />
        <Tooltip formatter={(valor, _nombre, { payload }) =>
          [`${horasODias(valor)} promedio (${plural(payload.tramos, 'tramo', 'tramos')})`, 'Tiempo']} />
        <Bar dataKey="promedio_horas" radius={[0, 4, 4, 0]}>
          {datos?.map((fila) => <Cell key={fila.etapa} fill={fila.cuello_de_botella ? COLOR_2 : COLOR} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
    {cuello && <p className="ind-nota">Cuello de botella: {cuello.nombre}, {horasODias(cuello.promedio_horas)} en promedio.</p>}
  </Panel>
}
