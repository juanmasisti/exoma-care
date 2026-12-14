import Panel from '../Panel.jsx'
import { plural } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 2: qué médicos derivan más estudios. Seudonimizados: el warehouse no guarda nombres.
export default function EstudiosPorMedico({ filtros, version }) {
  const { datos, error } = useIndicador('estudios-por-medico', filtros, version)
  const filas = datos?.map((fila) => ({ ...fila, medico: `${fila.etiqueta} · ${fila.especialidad}` }))
  const conReanalisis = filas?.filter((fila) => fila.reanalisis > 0) ?? []
  return <Panel id="estudios-por-medico" titulo="Médicos que más derivan" datos={filas} error={error}
    descripcion="Estudios solicitados por cada médico (los 10 primeros), incluidos los reanálisis.">
    <BarrasAcostadas datos={filas} categoria="medico" ancho={210} series={[['estudios', 'Estudios']]} />
    {conReanalisis.length > 0 && <p className="ind-nota">Reanálisis: {conReanalisis
      .map((fila) => `${fila.etiqueta}: ${plural(fila.reanalisis, 'reanálisis', 'reanálisis')}`).join(' · ')}</p>}
  </Panel>
}
