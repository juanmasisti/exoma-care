import { useEffect, useState } from 'react'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../services/api.js'
import { listStudyRequests, updateStudyStatus } from './api.js'
import { STATUS_LABELS } from './format.js'
import './estudios.css'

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
          : <form className="est-inline-form" onSubmit={saveStatus}>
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
          </form>}
    </section>
  </section></ClinicalLayout>
}
