import Panel from '../Panel.jsx'
import { usd, usdCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { Columnas } from './BarrasEstudios.jsx'

// Pregunta 12 (dólares): lo que paga el paciente y lo que cubre la obra social, por mes de pago.
export default function IngresosPorMes({ filtros, version }) {
  const { datos, error } = useIndicador('ingresos-por-mes', filtros, version)
  return <Panel id="ingresos-por-mes" titulo="Ingresos por mes (dólares)" datos={datos} error={error}
    descripcion="Presupuestos cobrados, separados en la parte del paciente y la de la obra social.">
    <Columnas datos={datos} categoria="etiqueta" formato={usd} ejeFormato={usdCorto}
      series={[['paciente_usd_cents', 'Paciente'], ['obra_social_usd_cents', 'Obra social']]} />
  </Panel>
}
