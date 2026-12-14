import Panel from '../Panel.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 16: efectivo, Mercado Pago o cubierto por la obra social.
export default function MediosDePago({ filtros, version }) {
  const { datos, error } = useIndicador('medios-de-pago', filtros, version)
  return <Panel id="medios-de-pago" titulo="Medios de pago" datos={datos} error={error}
    descripcion="Cómo se pagó cada estudio.">
    <BarrasAcostadas datos={datos} categoria="nombre" ancho={190}
      series={[['pagos', 'Pagos']]} />
    <p className="ind-nota">{datos?.map((fila) => `${fila.nombre}: ${fila.porcentaje}%`).join(' · ')}</p>
  </Panel>
}
