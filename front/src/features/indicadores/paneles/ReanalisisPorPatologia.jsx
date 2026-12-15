import Panel from '../Panel.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 21: cuántos reanálisis se piden y para qué patologías.
export default function ReanalisisPorPatologia({ filtros, version }) {
  const { datos, error } = useIndicador('reanalisis-por-patologia', filtros, version)
  return <Panel id="reanalisis-por-patologia" titulo="Reanálisis por patología" datos={datos} error={error}
    descripcion="Reanálisis pedidos y qué parte son del total de estudios de esa patología.">
    <BarrasAcostadas datos={datos} categoria="nombre" series={[['reanalisis', 'Reanálisis']]} />
    <p className="ind-nota">{datos?.map((fila) => `${fila.nombre}: ${fila.porcentaje}% de sus estudios`).join(' · ')}</p>
  </Panel>
}
