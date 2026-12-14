import Panel from '../Panel.jsx'
import { ars, arsCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { Columnas } from './BarrasEstudios.jsx'

// Pregunta 12 (pesos): lo cobrado al paciente en pesos, a la cotización del día. En su propio gráfico:
// pesos y dólares no comparten eje.
export default function IngresosEnPesos({ filtros, version }) {
  const { datos, error } = useIndicador('ingresos-por-mes', filtros, version)
  return <Panel id="ingresos-en-pesos" titulo="Cobrado en pesos por mes" datos={datos} error={error}
    descripcion="Pagos de pacientes en pesos (efectivo y Mercado Pago), a la cotización de cada pago.">
    <Columnas datos={datos} categoria="etiqueta" formato={ars} ejeFormato={arsCorto} series={[['ars_cents', 'Pesos']]} />
  </Panel>
}
