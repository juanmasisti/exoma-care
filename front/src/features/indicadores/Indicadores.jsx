import { useEffect, useState } from 'react'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { getEstado } from './api.js'
import Filtros from './Filtros.jsx'
import RemuestreoPorCentro from './paneles/RemuestreoPorCentro.jsx'
import { PANELES_DEMANDA_CLINICA } from './paneles/demandaClinica.js'
import { PANELES_ESTUDIOS_PAGOS } from './paneles/estudiosPagos.js'
import ResultadosPorPatologia from './paneles/ResultadosPorPatologia.jsx'
import TiemposBioinformatica from './paneles/TiemposBioinformatica.jsx'
import PompeUrgente from './paneles/PompeUrgente.jsx'
import Tarjetas from './Tarjetas.jsx'
import '../estudios/estudios.css'
import './indicadores.css'

// Cada área suma su panel al final. Todos reciben los mismos filtros.
const PANELES = [RemuestreoPorCentro, ...PANELES_ESTUDIOS_PAGOS, ResultadosPorPatologia, TiemposBioinformatica, PompeUrgente,
  ...PANELES_DEMANDA_CLINICA]

// Fija hasta que exista el botón "Actualizar datos": los paneles ya la reciben y no habrá que tocarlos.
const version = 0

export default function Indicadores({ session }) {
  const [filtros, setFiltros] = useState({ desde: '', hasta: '', provincia: '' })
  const [estado, setEstado] = useState(null)

  useEffect(() => { getEstado().then(setEstado).catch(() => setEstado(null)) }, [])

  return <ClinicalLayout session={session} pageLabel="Indicadores">
    <section className="est-page">
      <header className="est-header"><div>
        <span className="est-eyebrow">GERENCIA</span>
        <h1>Indicadores</h1>
        {/* Los datos son de la última corrida del ETL, no en vivo: hay que decirlo. */}
        <p>{estado?.finished_at ? `Datos actualizados al ${new Date(estado.finished_at + 'Z').toLocaleString('es-AR', { hour12: false })}` : 'El ETL todavía no corrió.'}</p>
      </div></header>
      <Filtros filtros={filtros} onCambio={setFiltros} />
      <Tarjetas filtros={filtros} version={version} />
      <div className="ind-grilla">
        {PANELES.map((Componente, i) => <Componente key={i} filtros={filtros} version={version} />)}
      </div>
    </section>
  </ClinicalLayout>
}
