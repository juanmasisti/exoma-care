import Panel from '../Panel.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 1: qué patologías se piden más. Un estudio con varias patologías cuenta en cada una.
export default function EstudiosPorPatologia({ filtros, version }) {
  const { datos, error } = useIndicador('estudios-por-patologia', filtros, version)
  return <Panel id="estudios-por-patologia" titulo="Estudios por patología" datos={datos} error={error}
    descripcion="Solicitudes por patología sospechada; un estudio con varias cuenta en cada una.">
    <BarrasAcostadas datos={datos} categoria="nombre" series={[['estudios', 'Estudios']]} />
  </Panel>
}
