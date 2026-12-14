import Panel from '../Panel.jsx'
import { plural, usd, usdCorto } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 17: cuánto se descuenta con cupones y qué médicos los reparten (seudonimizados).
export default function CuponesPorMedico({ filtros, version }) {
  const { datos, error } = useIndicador('cupones-por-medico', filtros, version)
  const filas = datos?.map((fila) => ({ ...fila, medico: `${fila.etiqueta} · ${fila.especialidad}` }))
  return <Panel id="cupones-por-medico" titulo="Descuentos con cupones por médico" datos={filas} error={error}
    descripcion="Descuento total de los cupones usados, según el médico que los repartió.">
    <BarrasAcostadas datos={filas} categoria="medico" ancho={210} formato={usd} ejeFormato={usdCorto}
      series={[['descuento_usd_cents', 'Descuento']]} />
    <p className="ind-nota">{filas?.map((fila) => `${fila.etiqueta}: ${plural(fila.cupones, 'cupón', 'cupones')}`).join(' · ')}</p>
  </Panel>
}
