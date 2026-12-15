import Panel from '../Panel.jsx'
import { usd } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 13: con qué obras sociales se paga más.
export default function ObrasSociales({ filtros, version }) {
  const { datos, error } = useIndicador('obras-sociales', filtros, version)
  return <Panel id="obras-sociales" titulo="Obras sociales más usadas" datos={datos} error={error}
    descripcion="Estudios pagados por obra social; Particular es sin obra social.">
    <BarrasAcostadas datos={datos} categoria="nombre" ancho={130}
      series={[['pagos', 'Estudios pagados']]}
      formato={(valor) => valor} />
    <p className="ind-nota">{datos?.map((fila) => `${fila.nombre}: ${usd(fila.usd_cents)}`).join(' · ')}</p>
  </Panel>
}
