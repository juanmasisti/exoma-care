import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Activity } from 'lucide-react'
import ClinicalLayout from '../../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../../services/api.js'
import { getStudyTracking } from './api.js'
import { STAGES, stageTitle } from './etapas.js'
import { dateLabel } from './fecha.js'
import LineaDeTiempo from '../historial/LineaDeTiempo.jsx'
import './turnos.css'

// Motivo del último descarte: el que cargó el administrativo al pedir el remuestreo por falta de calidad
// (siempre lo exige). Las muestras viejas descartadas por volumen no tienen motivo: texto genérico.
function resampleReason(samples) {
  const discarded = samples.filter((sample) => sample.status === 'discarded').at(-1)
  const reason = discarded?.events.findLast((event) => event.to_status === 'discarded')?.reason
  return reason || 'La muestra no tuvo la calidad necesaria para el análisis.'
}

export default function Seguimiento({ session }) {
  const { studyId } = useParams()
  const [tracking, setTracking] = useState(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    getStudyTracking(studyId).then((data) => { if (active) setTracking(data) })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
    return () => { active = false }
  }, [studyId, retry])

  const current = STAGES.findIndex(([key]) => key === tracking?.stage)
  const history = tracking?.samples.filter((sample) => sample.status === 'discarded') ?? []
  // Fecha de cada etapa de la muestra vigente (el back la arma desde su historial). Las etapas del estudio
  // (datos recibidos, análisis, resultado) no tienen fecha todavía: `studies` no se audita (decisión 021).
  const stageDates = STAGES.filter(([key]) => tracking?.stage_dates?.[key])
    .map(([key, title]) => ({ at: tracking.stage_dates[key], title }))
  return <ClinicalLayout session={session} pageLabel="Seguimiento"><section className="turnos-page turnos-patient">
    <header className="turnos-heading"><span>SEGUIMIENTO DEL ESTUDIO</span><h1><Activity aria-hidden="true" />Seguimiento</h1>
      <p>En qué etapa está tu estudio y tu muestra.</p></header>
    {error ? <div role="alert" className="turnos-error"><p>{error}</p><button type="button" onClick={() => { setError(''); setRetry((n) => n + 1) }}>Reintentar</button></div>
      : !tracking ? <p role="status" className="turnos-loading">Cargando seguimiento...</p>
        : <article className="turnos-card turnos-appointment" aria-labelledby="turnos-tracking-title">
          <h2 id="turnos-tracking-title">Estudio {tracking.code}: {stageTitle(tracking.stage)}</h2>
          {tracking.requires_new_extraction ? <div className="turnos-resample">
            <p>La muestra no sirvió para el análisis y hay que tomar una nueva. Es el mismo estudio: no tenés que pagar de nuevo.</p>
            <p><strong>Motivo:</strong> {resampleReason(tracking.samples)}</p>
            <Link className="turnos-action" to={`/paciente/turnos/reservar?estudio=${tracking.study_id}`}>Sacar turno nuevo</Link>
          </div>
            : <ol className="turnos-stages">{STAGES.map(([key, title, detail], index) =>
              <li key={key} className={index < current ? 'done' : index === current ? 'current' : 'pending'}
                aria-current={index === current ? 'step' : undefined}>
                <strong>{title}</strong>
                {index !== current && <span className="turnos-sr-only">{index < current ? ' (hecha)' : ' (por venir)'}</span>}
                {index === current && <small>{detail}</small>}
              </li>)}</ol>}
          {history.length > 0 && <section className="turnos-history" aria-labelledby="turnos-history-title">
            <h3 id="turnos-history-title">Muestras anteriores</h3>
            <ul>{history.map((sample) => <li key={sample.id}>
              {dateLabel(sample.events[0].at)}: {String(sample.volume_ml).replace('.', ',')} ml, descartada
            </li>)}</ul>
          </section>}
        </article>}
    {tracking && !tracking.requires_new_extraction && <LineaDeTiempo title="Fechas de tu muestra" items={stageDates}
      empty="Todavía no hay fechas: la primera es cuando el centro toma tu muestra." />}
  </section></ClinicalLayout>
}
