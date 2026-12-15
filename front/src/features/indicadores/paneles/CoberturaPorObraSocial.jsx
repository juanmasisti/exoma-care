import Panel from '../Panel.jsx'
import { usd } from '../formatoEstudios.jsx'
import { useIndicador } from '../useIndicador.js'
import { BarrasAcostadas } from './BarrasEstudios.jsx'

// Pregunta 14: qué porcentaje cubre cada obra social en promedio y cuánto paga el paciente.
export default function CoberturaPorObraSocial({ filtros, version }) {
  const { datos, error } = useIndicador('cobertura-por-obra-social', filtros, version)
  const filas = datos?.map((fila) => ({ ...fila, paciente_porcentaje: Math.round((100 - fila.cobertura_promedio) * 10) / 10 }))
  return <Panel id="cobertura-por-obra-social" titulo="Cobertura promedio por obra social" datos={filas} error={error}
    descripcion="Parte del presupuesto que cubre la obra social y parte que paga el paciente, en promedio.">
    <BarrasAcostadas datos={filas} categoria="nombre" ancho={130} dominio={[0, 100]} formato={(valor) => `${valor}%`}
      series={[['cobertura_promedio', 'Obra social'], ['paciente_porcentaje', 'Paciente']]} />
    <p className="ind-nota">{filas?.map((fila) => `${fila.nombre}: el paciente paga ${usd(fila.paciente_promedio_usd_cents)} en promedio`).join(' · ')}</p>
  </Panel>
}
