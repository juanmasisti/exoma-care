import { useEffect, useState } from 'react'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { getEstado } from './api.js'
import RemuestreoPorCentro from './paneles/RemuestreoPorCentro.jsx'

export default function Indicadores({ session }) {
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
      <RemuestreoPorCentro />
    </section>
  </ClinicalLayout>
}
