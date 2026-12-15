import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, ArrowLeft, Search, X } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import { errorMessage } from '../../services/api.js'
import { getPatient, listPatients } from '../pacientes/api.js'
import { createStudyRequest, getPathologyCatalog, getStudyRequest, requestReanalysis } from './api.js'
import { selectedGenes } from './genes.js'
import SolicitudGenes from './SolicitudGenes.jsx'
import { estimateTotalCents, money, REANALYSIS_DISCOUNT_PERCENT } from './format.js'
import './estudios.css'

// También arma el reanálisis (EC-14): ruta /estudios/:studyId/reanalisis, mismo paciente y exoma.
export default function NuevaSolicitud({ session }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { studyId } = useParams()
  const reanalysis = Boolean(studyId)
  const [origin, setOrigin] = useState(null)
  const [originError, setOriginError] = useState('')
  const [catalog, setCatalog] = useState(null)
  const [catalogError, setCatalogError] = useState('')
  const [patientQuery, setPatientQuery] = useState('')
  const [patientResults, setPatientResults] = useState([])
  const [patient, setPatient] = useState(null)
  const [codes, setCodes] = useState([])
  const [extraGenes, setExtraGenes] = useState([])
  const [secondary, setSecondary] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    getPathologyCatalog().then((data) => { if (active) setCatalog(data) })
      .catch((failure) => { if (active) setCatalogError(errorMessage(failure)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!reanalysis) return undefined
    let active = true
    getStudyRequest(studyId).then((data) => { if (active) setOrigin(data) })
      .catch((failure) => { if (active) setOriginError(errorMessage(failure)) })
    return () => { active = false }
  }, [reanalysis, studyId])

  // Paciente precargado desde la ficha (?paciente=ID): se pide directo, aunque no esté en la primera página.
  const presetId = Number(params.get('paciente')) || null
  useEffect(() => {
    if (reanalysis || !presetId) return undefined
    let active = true
    getPatient(presetId).then((data) => { if (active) setPatient(data) }).catch(() => {})
    return () => { active = false }
  }, [presetId, reanalysis])

  useEffect(() => {
    if (reanalysis) return undefined
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const result = await listPatients(patientQuery, 0, controller.signal)
        if (!controller.signal.aborted) setPatientResults(result.items)
      } catch { /* la búsqueda se reintenta al seguir escribiendo */ }
    }, 250)
    return () => { clearTimeout(timer); controller.abort() }
  }, [patientQuery, reanalysis])

  // En un reanálisis no se repiten genes ya analizados en ese exoma (entrevista con el PO).
  const analyzed = useMemo(() => new Set(origin?.analyzed_genes || []), [origin])
  const { extras, totalGenes } = selectedGenes({ catalog, codes, extraGenes, analyzed })
  const canSubmit = (reanalysis ? Boolean(origin) : Boolean(patient) && codes.length > 0) && totalGenes > 0 && !submitting
  const backTo = reanalysis ? `/estudios/${studyId}` : '/estudios'


  async function submit(event) {
    event.preventDefault()
    if (!canSubmit) return
    setSubmitting(true); setError('')
    try {
      const created = reanalysis
        ? await requestReanalysis(studyId, { pathology_codes: codes, additional_genes: extraGenes, include_secondary_findings: secondary })
        : await createStudyRequest({ patient_id: patient.id, pathology_codes: codes, additional_genes: extraGenes, include_secondary_findings: secondary })
      navigate(`/estudios/${created.id}`)
    } catch (failure) {
      setError(errorMessage(failure)); setSubmitting(false)
    }
  }

  if (reanalysis && originError) {
    return <ClinicalLayout session={session} pageLabel="Reanálisis"><section className="est-page">
      <Link to={backTo} className="est-back"><ArrowLeft size={14} aria-hidden="true" />Volver al estudio</Link>
      <div role="alert" className="est-error"><p>{originError}</p></div>
    </section></ClinicalLayout>
  }

  return <ClinicalLayout session={session} pageLabel={reanalysis ? 'Reanálisis' : 'Nueva solicitud'}><section className="est-page">
    <Link to={backTo} className="est-back"><ArrowLeft size={14} aria-hidden="true" />{reanalysis ? 'Volver al estudio' : 'Volver a las solicitudes'}</Link>
    {reanalysis
      ? <header className="est-header"><div><span className="est-eyebrow">REANÁLISIS DEL ESTUDIO #{studyId}</span><h1>Solicitar reanálisis</h1><p>Se vuelve a analizar el mismo exoma con otros genes: no hace falta extracción ni envío. Tiene un {REANALYSIS_DISCOUNT_PERCENT} % de descuento y no admite cupones.</p></div></header>
      : <header className="est-header"><div><span className="est-eyebrow">SOLICITUD DE ESTUDIO</span><h1>Nueva solicitud</h1><p>Elegí el paciente y las patologías sospechadas. Los genes se completan solos y podés sumar los que necesites.</p></div></header>}
    <form onSubmit={submit} className="est-grid">
      <div className="est-stack">
        <section className="est-card" aria-labelledby="est-patient-title">
          <h2 id="est-patient-title">1. Paciente</h2>
          {reanalysis ? (!origin ? <p role="status" className="est-loading">Cargando estudio de origen...</p>
            : <>
              <p className="est-help" style={{ marginTop: 0 }}>{origin.patient_name || `Paciente ${origin.patient_id}`} · estudio de origen #{origin.id}</p>
              <h3>Ya analizados en este exoma</h3>
              <ul className="est-chips" aria-label="Genes ya analizados">{origin.analyzed_genes.map((gene) => <li key={gene} className="est-chip est-chip-muted">{gene}</li>)}</ul>
              <p className="est-help">Estos genes no se vuelven a pedir.</p>
            </>)
            : patient ? <div className="est-chips"><span className="est-chip est-chip-catalog">{patient.last_name}, {patient.first_name} · DNI {patient.dni}<button type="button" aria-label="Quitar paciente" onClick={() => setPatient(null)}><X size={13} aria-hidden="true" /></button></span></div>
            : <>
              <label htmlFor="est-patient-search">Buscar paciente</label>
              <input id="est-patient-search" type="search" maxLength={100} value={patientQuery} placeholder="Nombre, apellido o DNI" onChange={(event) => setPatientQuery(event.target.value)} />
              {patientResults.length === 0 ? <p className="est-help"><Search size={12} aria-hidden="true" /> No hay pacientes para esa búsqueda. Primero registrá al paciente desde Pacientes.</p>
                : <ul className="est-patient-results">{patientResults.map((item) => <li key={item.id}><button type="button" aria-pressed="false" onClick={() => setPatient(item)}><span>{item.last_name}, {item.first_name}</span><small>DNI {item.dni}</small></button></li>)}</ul>}
            </>}
        </section>

        <SolicitudGenes catalog={catalog} catalogError={catalogError} codes={codes} onCodesChange={setCodes}
          extraGenes={extraGenes} onExtraGenesChange={setExtraGenes} secondary={secondary} onSecondaryChange={setSecondary}
          analyzed={analyzed} pathologiesOptional={reanalysis} />
      </div>

      <aside className="est-aside" aria-label="Resumen">
        <section className="est-card">
          <h2>Resumen</h2>
          <dl className="est-dl">
            <dt>Paciente</dt><dd>{reanalysis ? (origin?.patient_name || '—') : patient ? `${patient.last_name}, ${patient.first_name}` : 'Sin elegir'}</dd>
            <dt>Patologías</dt><dd>{codes.length || 'Sin elegir'}</dd>
            <dt>Genes</dt><dd>{totalGenes}</dd>
            <dt>Presupuesto estimado</dt><dd>{totalGenes ? money(estimateTotalCents(totalGenes, reanalysis)) : '—'}<small>USD 500 hasta 5 genes, más USD 30 por cada gen adicional{reanalysis ? `, con ${REANALYSIS_DISCOUNT_PERCENT} % de descuento por reanálisis` : ''}. El presupuesto oficial lo emite administración.</small></dd>
          </dl>
          {error && <div role="alert" className="est-error" style={{ marginTop: 16 }}><AlertCircle size={15} aria-hidden="true" /><p>{error}</p></div>}
          <div className="est-actions"><button type="submit" className="est-primary" disabled={!canSubmit}>{submitting ? 'Enviando...' : reanalysis ? 'Solicitar reanálisis' : 'Crear solicitud'}</button></div>
        </section>
      </aside>
    </form>
  </section></ClinicalLayout>
}
