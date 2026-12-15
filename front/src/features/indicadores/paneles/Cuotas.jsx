import Panel from '../Panel.jsx'
import { useIndicador } from '../useIndicador.js'
import { Columnas } from './BarrasEstudios.jsx'

// Pregunta 16: en cuántas cuotas pagan los pacientes (el efectivo es 1 pago).
export default function Cuotas({ filtros, version }) {
  const { datos, error } = useIndicador('cuotas', filtros, version)
  return <Panel id="cuotas" titulo="Pagos en cuotas" datos={datos} error={error}
    descripcion="Cantidad de cuotas de los pagos de pacientes; el efectivo cuenta como un pago.">
    <Columnas datos={datos} categoria="etiqueta" series={[['pagos', 'Pagos']]} />
  </Panel>
}
