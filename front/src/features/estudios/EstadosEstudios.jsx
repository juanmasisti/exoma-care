import { useEffect, useState } from 'react'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../services/api.js'
import { listStudyRequests, listStudySamples, updateSampleStatus, updateStudyStatus } from './api.js'
import { STATUS_LABELS } from './format.js'
import RemuestreoCalidad from './RemuestreoCalidad.jsx'
import { canRequestQualityResample } from './remuestreo.js'
import './estudios.css'

const SAMPLE_STATUS_LABELS = {
  ready_for_pickup: 'Lista para retirar',
  with_transporter: 'Con el transportista',
  received: 'Recibida en laboratorio central',
  in_sample_set: 'En lote',
  in_transit_to_sequencing_lab: 'En viaje al laboratorio de secuenciación',
  discarded: 'Descartada',
}

export default function EstadosEstudios({ session }) {
  const [studies, setStudies] = useState(null)
  const [selectedId, setSelectedId] = useState('')
  const [selectedStatus, setSelectedStatus] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [saving, setSaving] = useState(false)
  const [retry, setRetry] = useState(0)
  const selectedStudy = studies?.find((study) => String(study.id) === selectedId)

  useEffect(() => {
    let active = true
    listStudyRequests()
      .then((data) => { if (active) setStudies(data) })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
    return () => { active = false }
  }, [retry])

  function chooseStudy(id) {
    const study = studies?.find((item) => String(item.id) === id)
    setSelectedId(id)
    setSelectedStatus(study?.status || '')
    setError('')
    setSuccess('')
  }

  async function saveStatus(event) {
    event.preventDefault()
    if (!selectedStudy || !selectedStatus || selectedStatus === selectedStudy.status) return
    setSaving(true)
    setError('')
    setSuccess('')
    try {
      const updatedStudy = await updateStudyStatus(selectedStudy.id, selectedStatus)
      setStudies((current) => current.map((study) => (
        study.id === updatedStudy.id ? { ...study, status: updatedStudy.status } : study
      )))
      setSelectedStatus(updatedStudy.status)
      setSuccess(`El estudio #${updatedStudy.id} ahora está en estado "${STATUS_LABELS[updatedStudy.status]}".`)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setSaving(false)
    }
  }

  return <ClinicalLayout session={session} pageLabel="Estados de Estudios"><section className="est-page">
    <header className="est-header"><div>
      <span className="est-eyebrow">GESTIÓN ADMINISTRATIVA</span>
      <h1>Estados de Estudios</h1>
      <p>Seleccioná un estudio y asignale manualmente un nuevo estado.</p>
    </div></header>
    <section className="est-card">
      {error && <div role="alert" className="est-error"><p>{error}</p>{!studies && <button type="button" onClick={() => { setError(''); setRetry((value) => value + 1) }}>Reintentar</button>}</div>}
      {!studies ? <p role="status" className="est-loading">Cargando estudios...</p>
        : studies.length === 0 ? <div className="est-empty"><h3>Todavía no hay estudios</h3><p>Los estudios creados aparecerán en esta lista.</p></div>
          : <><form className="est-inline-form" onSubmit={saveStatus}>
            <div>
              <label htmlFor="study-status-study">Estudio</label>
              <select id="study-status-study" value={selectedId} onChange={(event) => chooseStudy(event.target.value)} disabled={saving} required>
                <option value="">Seleccioná un estudio</option>
                {studies.map((study) => (
                  <option key={study.id} value={study.id}>
                    #{study.id} — {study.patient_name || `Paciente ${study.patient_id}`} — {STATUS_LABELS[study.status] || study.status}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="study-status-value">Nuevo estado</label>
              <select id="study-status-value" value={selectedStatus} onChange={(event) => { setSelectedStatus(event.target.value); setSuccess('') }} disabled={!selectedStudy || saving} required>
                <option value="">Seleccioná un estado</option>
                {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            {selectedStudy && <p className="est-help">Estado actual: <strong>{STATUS_LABELS[selectedStudy.status] || selectedStudy.status}</strong></p>}
            <div><button className="est-primary" type="submit" disabled={!selectedStudy || !selectedStatus || selectedStatus === selectedStudy.status || saving}>
              {saving ? 'Guardando...' : 'Guardar estado'}
            </button></div>
            {success && <p role="status" className="est-success">{success}</p>}
          </form>
          {selectedStudy && <SampleStatusForm key={selectedStudy.id} study={selectedStudy} onStudyStatus={(status) => {
            setStudies((current) => current.map((study) => (study.id === selectedStudy.id ? { ...study, status } : study)))
            setSelectedStatus(status)
          }} />}
          </>}
    </section>
  </section></ClinicalLayout>
}

// Segundo selector, solo para la muestra: el estudio puede estar "listo para retirar"
// mientras la muestra sigue avanzando por sus propios estados logísticos.
function SampleStatusForm({ study, onStudyStatus }) {
  const [samples, setSamples] = useState(null)
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [selectedStatus, setSelectedStatus] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [saving, setSaving] = useState(false)
  const [reload, setReload] = useState(0)
  const selectedSample = samples?.find((sample) => String(sample.id) === selectedSampleId)
  const currentSample = samples?.find((sample) => sample.is_current)

  // El padre remonta este formulario por estudio (key), así que arranca limpio en cada fetch.
  useEffect(() => {
    let active = true
    listStudySamples(study.id)
      .then((data) => {
        if (!active) return
        setSamples(data)
        const current = data.find((sample) => sample.is_current) || data[0]
        if (current) { setSelectedSampleId(String(current.id)); setSelectedStatus(current.status) }
      })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
    return () => { active = false }
  }, [study.id, reload])

  function resampled(result) {
    onStudyStatus(result.study_status)
    setSuccess('Se pidió el remuestreo: el estudio quedó en "Requiere remuestreo" y se avisó al paciente.')
    // Se oculta el botón ya, sin esperar la recarga: la muestra quedó descartada.
    setSamples((current) => current.map((sample) => (sample.is_current ? { ...sample, is_current: false, status: 'discarded' } : sample)))
    setReload((value) => value + 1)
  }

  function chooseSample(id) {
    const sample = samples?.find((item) => String(item.id) === id)
    setSelectedSampleId(id)
    setSelectedStatus(sample?.status || '')
    setError(''); setSuccess('')
  }

  async function saveSampleStatus(event) {
    event.preventDefault()
    if (!selectedSample || !selectedStatus || selectedStatus === selectedSample.status) return
    setSaving(true); setError(''); setSuccess('')
    try {
      const updated = await updateSampleStatus(study.id, selectedSample.id, selectedStatus)
      setSamples((current) => current.map((sample) => (
        sample.id === updated.id ? { ...sample, status: updated.status, is_current: updated.is_current } : sample
      )))
      setSelectedStatus(updated.status)
      setSuccess(`La muestra #${updated.id} ahora está "${SAMPLE_STATUS_LABELS[updated.status] || updated.status}".`)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setSaving(false)
    }
  }

  return <><form className="est-inline-form" onSubmit={saveSampleStatus} style={{ marginTop: 20 }}>
    <h3>Estado de la muestra</h3>
    {error && <div role="alert" className="est-error"><p>{error}</p></div>}
    {!samples ? <p role="status" className="est-loading">Cargando muestras...</p>
      : samples.length === 0 ? <p className="est-help">Este estudio todavía no tiene muestras.</p>
        : <>
          <div>
            <label htmlFor="sample-status-sample">Muestra</label>
            <select id="sample-status-sample" value={selectedSampleId} onChange={(event) => chooseSample(event.target.value)} disabled={saving} required>
              <option value="">Seleccioná una muestra</option>
              {samples.map((sample) => (
                <option key={sample.id} value={sample.id}>
                  #{sample.id} — {SAMPLE_STATUS_LABELS[sample.status] || sample.status}{sample.is_current ? ' · vigente' : ''}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="sample-status-value">Nuevo estado de la muestra</label>
            <select id="sample-status-value" value={selectedStatus} onChange={(event) => { setSelectedStatus(event.target.value); setSuccess('') }} disabled={!selectedSample || saving} required>
              <option value="">Seleccioná un estado</option>
              {Object.entries(SAMPLE_STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
          {selectedSample && <p className="est-help">Estado actual de la muestra: <strong>{SAMPLE_STATUS_LABELS[selectedSample.status] || selectedSample.status}</strong></p>}
          <div><button className="est-primary" type="submit" disabled={!selectedSample || !selectedStatus || selectedStatus === selectedSample.status || saving}>
            {saving ? 'Guardando...' : 'Guardar estado de muestra'}
          </button></div>
          {success && <p role="status" className="est-success">{success}</p>}
        </>}
  </form>
  {canRequestQualityResample(currentSample) && <RemuestreoCalidad key={currentSample.id} study={study} sample={currentSample} onDone={resampled} />}
  </>
}
