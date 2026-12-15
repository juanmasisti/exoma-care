import { useEffect, useState } from 'react'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../services/api.js'
import { actualizarDatos, getEstado } from './api.js'
import Filtros from './Filtros.jsx'
import RemuestreoPorCentro from './paneles/RemuestreoPorCentro.jsx'
import { PANELES_DEMANDA_CLINICA } from './paneles/demandaClinica.js'
import { PANELES_ESTUDIOS_PAGOS } from './paneles/estudiosPagos.js'
import ResultadosPorPatologia from './paneles/ResultadosPorPatologia.jsx'
import TiemposBioinformatica from './paneles/TiemposBioinformatica.jsx'
import TiemposLogistica from './paneles/TiemposLogistica.jsx'
import PompeUrgente from './paneles/PompeUrgente.jsx'
import Tarjetas from './Tarjetas.jsx'
import '../estudios/estudios.css'
import './indicadores.css'

// Cada área suma su panel al final. Todos reciben los mismos filtros.
// Tiempos en logística va antes que bioinformática: juntos recorren el circuito de pago a resultado (pregunta 5).
const PANELES = [RemuestreoPorCentro, ...PANELES_ESTUDIOS_PAGOS, ResultadosPorPatologia, TiemposLogistica,
  TiemposBioinformatica, PompeUrgente, ...PANELES_DEMANDA_CLINICA]

export default function Indicadores({ session }) {
  const [filtros, setFiltros] = useState({ desde: '', hasta: '', provincia: '' })
  const [estado, setEstado] = useState(null)
  // Sube con cada "Actualizar datos": los paneles y las tarjetas la reciben y vuelven a pedir sus datos.
  const [version, setVersion] = useState(0)
  const [actualizando, setActualizando] = useState(false)
  const [errorActualizar, setErrorActualizar] = useState('')
  const puedeActualizar = session?.role === 'super_admin'

  async function actualizar() {
    setActualizando(true); setErrorActualizar('')
    try {
      setEstado(await actualizarDatos())
      setVersion((v) => v + 1)
    } catch (falla) {
      setErrorActualizar(errorMessage(falla))
    } finally {
      setActualizando(false)
    }
  }

  useEffect(() => { getEstado().then(setEstado).catch(() => setEstado(null)) }, [])

  return <ClinicalLayout session={session} pageLabel="Indicadores">
    <section className="est-page">
      <header className="est-header"><div>
        <span className="est-eyebrow">GERENCIA</span>
        <h1>Indicadores</h1>
        {/* Los datos son de la última corrida del ETL, no en vivo: hay que decirlo. */}
        <p>{estado?.finished_at ? `Datos actualizados al ${new Date(estado.finished_at + 'Z').toLocaleString('es-AR', { hour12: false })}` : 'El ETL todavía no corrió.'}</p>
      </div>
      {puedeActualizar && <button type="button" className="est-primary" onClick={actualizar} disabled={actualizando}>
        {actualizando ? 'Actualizando…' : 'Actualizar datos'}</button>}
      </header>
      {errorActualizar && <p role="alert" className="est-error">{errorActualizar}</p>}
      <Filtros filtros={filtros} onCambio={setFiltros} />
      <Tarjetas filtros={filtros} version={version} />
      <div className="ind-grilla">
        {PANELES.map((Componente, i) => <Componente key={i} filtros={filtros} version={version} />)}
      </div>
    </section>
  </ClinicalLayout>
}
