import { useEffect, useState } from 'react'
import { Stethoscope } from 'lucide-react'
import ClinicalLayout from '../../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../../services/api.js'
import { grantPhysicianAccess, listMyPhysicians, revokePhysicianAccess } from './api.js'
import '../../logistica/turnos/turnos.css'

const ACCESS_LABELS = { creator: 'Te dio de alta', granted: 'Con acceso', none: 'Sin acceso', open: 'Puede acceder' }

// El paciente elige qué médicos de la institución ven y editan su historia clínica, además del que lo dio
// de alta (siempre tiene acceso). Sirve, por ejemplo, para cambiar de médico.
export default function MedicosConAcceso({ session }) {
  const [physicians, setPhysicians] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busyId, setBusyId] = useState(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    listMyPhysicians().then((data) => { if (active) setPhysicians(data) })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
    return () => { active = false }
  }, [retry])

  async function toggle(physician) {
    const granting = physician.access !== 'granted'
    setBusyId(physician.id); setError(''); setNotice('')
    try {
      await (granting ? grantPhysicianAccess(physician.id) : revokePhysicianAccess(physician.id))
      // Al elegir el primer médico, una ficha abierta deja de verse para el resto (y al quitar el último, se abre).
      setPhysicians(await listMyPhysicians())
      setNotice(granting ? `${physician.name} ya puede ver y editar tu historia clínica.`
        : `${physician.name} ya no puede ver tu historia clínica.`)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setBusyId(null)
    }
  }

  return <ClinicalLayout session={session}><section className="turnos-page turnos-patient">
    <header className="turnos-heading"><span>PORTAL DEL PACIENTE</span><h1><Stethoscope aria-hidden="true" />Mis médicos</h1>
      <p>Elegí qué médicos de la institución pueden ver y editar tu historia clínica. El médico que te dio de alta
        siempre tiene acceso.</p></header>
    {error && <div role="alert" className="turnos-error"><p>{error}</p>
      {!physicians && <button type="button" onClick={() => { setError(''); setRetry((n) => n + 1) }}>Reintentar</button>}</div>}
    {notice && <div role="status" className="turnos-note"><p>{notice}</p></div>}
    {physicians?.some((physician) => physician.access === 'open') && <div className="turnos-note"><p>Tu historia clínica no
      tiene un médico que te haya dado de alta registrado: hoy la pueden ver todos los médicos de la institución. Cuando
      le des acceso a uno, solo podrán verla los médicos que elijas.</p></div>}
    {!physicians ? !error && <p role="status" className="turnos-loading">Cargando médicos...</p>
      : physicians.length === 0 ? <div className="turnos-card"><p className="turnos-empty">No hay médicos cargados en la institución.</p></div>
        : <ul className="turnos-list">{physicians.map((physician) => <li key={physician.id} className="turnos-card">
          <h2>{physician.name}</h2>
          <span className="turnos-badge">{ACCESS_LABELS[physician.access]}</span>
          {(physician.specialty || physician.license_number) && <p className="turnos-empty">
            {[physician.specialty, physician.license_number && `Matrícula ${physician.license_number}`].filter(Boolean).join(' · ')}</p>}
          {physician.access !== 'creator' && <p><button type="button" disabled={busyId !== null} onClick={() => toggle(physician)}
            className={physician.access !== 'granted' ? 'turnos-action' : undefined}>
            {busyId === physician.id ? 'Guardando...' : physician.access !== 'granted' ? 'Dar acceso' : 'Quitar acceso'}</button></p>}
        </li>)}</ul>}
  </section></ClinicalLayout>
}
