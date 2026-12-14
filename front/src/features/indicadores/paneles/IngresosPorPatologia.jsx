import Panel from '../Panel.jsx'
import { usd, usdCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 18: ingresos y ticket promedio por patología.
export default function IngresosPorPatologia({ filtros, version }) {
  const { datos, error } = useIndicador('ingresos-por-patologia', filtros, version)
  return <Panel id="ingresos-por-patologia" titulo="Ingresos por patología" datos={datos} error={error}
    descripcion="Dólares cobrados (paciente y obra social) por patología del estudio.">
    <BarrasAcostadas datos={datos} categoria="nombre" formato={usd} ejeFormato={usdCorto}
      series={[['usd_cents', 'Ingresos']]} />
    <p className="ind-nota">{datos?.map((fila) => `${fila.nombre}: ticket ${usd(fila.ticket_promedio_usd_cents)}`).join(' · ')}</p>
  </Panel>
}
