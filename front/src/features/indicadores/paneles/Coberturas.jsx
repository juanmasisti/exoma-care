import Panel from '../Panel.jsx'
import { horasODias } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 15: cuántas coberturas se rechazan y cuánto tarda la autorización.
export default function Coberturas({ filtros, version }) {
  const { datos, error } = useIndicador('coberturas', filtros, version)
  return <Panel id="coberturas" titulo="Coberturas autorizadas y rechazadas" datos={datos} error={error}
    descripcion="Pedidos de cobertura por obra social y tiempo promedio hasta la respuesta.">
    <BarrasAcostadas datos={datos} categoria="nombre" ancho={130}
      series={[['autorizadas', 'Autorizadas'], ['rechazadas', 'Rechazadas'], ['pendientes', 'Pendientes', '#94a3b8']]} />
    <ul className="ind-nota">{datos?.map((fila) => <li key={fila.nombre}>
      {fila.nombre}: {fila.porcentaje_rechazo}% rechazadas, responde en {horasODias(fila.horas_promedio)} en promedio</li>)}</ul>
  </Panel>
}
