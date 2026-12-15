import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Activity, AlertCircle, CalendarDays, CheckCircle2, ClipboardList, Dna, History, Mail, RefreshCw, Search, UserRound } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import ClinicalLayout from '../../components/layout/ClinicalLayout.jsx'
import PatologiaSelect from './components/PatologiaSelect.jsx'
import { api, errorMessage } from '../../services/api.js'
import { fetchBioinformaticsHistory, fetchBioinformaticsStudies } from '../../services/bioinformaticaService.js'
import './bioinformatics.css'

const SECTIONS = new Set(['inicio', 'disponibles', 'analisis', 'historial'])
const BIOINFORMATICS_AVAILABLE = 'en_area_bioinformatica'
const BIOINFORMATICS_ACTIVE = 'en_analisis'
const BIOINFORMATICS_COMPLETE = 'resultado_disponible'

function displayDate(value) {
  if (!value) return null
  const dateOnly = typeof value === 'string' && /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  const date = dateOnly
    ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))
    : new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return dateOnly ? date.toLocaleDateString('es-AR') : date.toLocaleString('es-AR')
}

function displayValue(value) {
  if (value === null || value === undefined || value === '') return null
  if (typeof value === 'boolean') return value ? 'Sí' : 'No'
  if (Array.isArray(value)) return value.length ? value : null
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function studyGenes(study) {
  return normalizeGenes(study?.genes)
}

function normalizeGenes(value) {
  if (!Array.isArray(value)) return []
  return [...new Set(value
    .map((gene) => (typeof gene === 'string' ? gene : gene?.symbol))
    .filter((gene) => typeof gene === 'string' && gene.trim())
    .map((gene) => gene.trim()))]
}

function studyPathologies(study) {
  if (!Array.isArray(study?.pathologies)) return []
  return study.pathologies
    .map((item) => (typeof item === 'string'
      ? { code: item, name: item, genes: null }
      : {
        code: item?.code || item?.codigo || '',
        name: item?.name || item?.nombre || item?.code || item?.codigo || '',
        genes: Array.isArray(item?.genes) ? normalizeGenes(item.genes) : null,
      }))
    .filter((item) => item.code)
}

function completedCodes(study) {
  return new Set((study?.results || []).map((item) => String(item.codigo_patologia || '').trim().toUpperCase()))
}

function sameUserId(left, right) {
  return left !== null && left !== undefined
    && right !== null && right !== undefined
    && String(left) === String(right)
}

function pendingPathologies(study) {
  const done = completedCodes(study)
  return studyPathologies(study).filter((item) => !done.has(item.code.trim().toUpperCase()))
}

function sameVariant(a, b) {
  if (a?.gen && b?.gen && a?.hgvs_c && b?.hgvs_c) return a.gen === b.gen && a.hgvs_c === b.hgvs_c
  return a?.id !== undefined && a.id === b?.id
}

function PatientDetails({ patient }) {
  if (!patient) return <p className="bioinformatics-muted">No hay información del paciente asociada a este estudio.</p>

  const fields = [
    ['Documento', patient.dni],
    ['Fecha de nacimiento', displayDate(patient.fecha_nacimiento)],
    ['Correo', patient.email],
    ['Teléfono', patient.telefono],
    ['Tipo de sospecha', patient.suspicion_type],
    ['Antecedentes familiares', patient.family_history],
    ['Alta de ficha', displayDate(patient.created_at)],
    ['Última actualización', displayDate(patient.updated_at)],
  ].filter(([, value]) => displayValue(value))

  const revision = patient.clinical_revision || {}
  const symptoms = revision.symptoms || []
  const suspicions = revision.suspicions || []
  const physician = patient.physician

  return <div className="bioinformatics-patient-details">
    <div className="bioinformatics-data-grid">
      {fields.map(([label, value]) => <div key={label} className="bioinformatics-data-field">
        <span>{label}</span><strong>{displayValue(value)}</strong>
      </div>)}
    </div>
    {physician && <section className="bioinformatics-related-record">
      <h3>Médico tratante</h3>
      <p>{[physician.nombre, physician.apellido].filter(Boolean).join(' ')}</p>
      {[
        ['Especialidad', physician.specialty],
        ['Matrícula', physician.license_number],
        ['Correo', physician.email],
      ].filter(([, value]) => value).map(([label, value]) => <small key={label}><strong>{label}:</strong> {value}</small>)}
    </section>}
    {symptoms.length > 0 && <section className="bioinformatics-related-record">
      <h3>Síntomas registrados</h3>
      <ul>{symptoms.map((item, index) => <li key={`${item.id ?? item.code ?? item.name ?? index}`}>
        {[item.label, item.name, item.code].filter(Boolean).join(' · ') || displayValue(item)}
      </li>)}</ul>
    </section>}
    {suspicions.length > 0 && <section className="bioinformatics-related-record">
      <h3>Sospechas clínicas registradas</h3>
      <ul>{suspicions.map((item, index) => <li key={`${item.pathology_id ?? item.code ?? index}`}>
        {[item.pathology_name, item.name, item.code, item.rationale].filter(Boolean).join(' · ') || displayValue(item)}
      </li>)}</ul>
    </section>}
  </div>
}

function StudyResult({ study }) {
  if (Array.isArray(study.results) && study.results.length > 0) {
    return <div className="bioinformatics-result-details">{study.results.map((result) => <section key={result.codigo_patologia}>
      <h3>{result.codigo_patologia}</h3>
      <p><strong>Diagnóstico registrado:</strong> {result.resultado_diagnostico}</p>
      <ul className="bioinformatics-variant-list">{(result.variantes_detectadas || []).map((variant, index) => <li key={`${variant.gen}-${variant.hgvs_c}-${index}`}>
        <strong>{[variant.gen, variant.hgvs_c, variant.proteina].filter(Boolean).join(' · ')}</strong>
        {variant.clasificacion && <small>{variant.clasificacion}</small>}
      </li>)}</ul>
      {result.observaciones && <p><strong>Observaciones:</strong> {result.observaciones}</p>}
      {result.hallazgos_secundarios?.length > 0 && <p><strong>Hallazgos secundarios:</strong> {result.hallazgos_secundarios.map(displayValue).join(' · ')}</p>}
      {result.fecha_reevaluacion && <p><strong>Fecha de reevaluación:</strong> {displayDate(result.fecha_reevaluacion)}</p>}
    </section>)}</div>
  }
  return <div className="bioinformatics-result-details">
    {study.codigo_patologia && <p><strong>Código de patología:</strong> {study.codigo_patologia}</p>}
    {study.resultado_diagnostico && <p><strong>Diagnóstico registrado:</strong> {study.resultado_diagnostico}</p>}
    {study.observaciones && <p><strong>Observaciones:</strong> {study.observaciones}</p>}
    {study.variantes_detectadas?.length > 0 && <section>
      <h3>Variantes registradas</h3>
      <ul className="bioinformatics-variant-list">{study.variantes_detectadas.map((variant, index) => <li key={`${variant.gen}-${variant.hgvs_c}-${index}`}>
        <strong>{[variant.gen, variant.hgvs_c, variant.proteina].filter(Boolean).join(' · ')}</strong>
        {variant.clasificacion && <small>{variant.clasificacion}</small>}
      </li>)}</ul>
    </section>}
    {study.hallazgos_secundarios?.length > 0 && <section>
      <h3>Hallazgos secundarios</h3>
      <ul>{study.hallazgos_secundarios.map((finding, index) => <li key={finding.id ?? index}>{displayValue(finding)}</li>)}</ul>
    </section>}
    {study.fecha_reevaluacion && <p><strong>Fecha de reevaluación:</strong> {displayDate(study.fecha_reevaluacion)}</p>}
  </div>
}

function PathologyAnalysisCard({ study, pathology, result, includeSecondaryFindings, busy, onSave, onError }) {
  const genes = Array.isArray(pathology?.genes) ? pathology.genes : studyGenes(study)
  const savedProgress = Object.values(study.analysis_progress || {})[0]
  const [pathologyCode, setPathologyCode] = useState(
    pathology?.code || savedProgress?.codigo_patologia || study.codigo_patologia || '',
  )
  const pathologyKey = (pathology?.code || pathologyCode).trim().toLowerCase()
  const progress = study.analysis_progress?.[pathologyKey] || {}
  const completedGenes = progress.genes_completed || []
  const nextGene = genes.find((symbol) => !completedGenes.some(
    (completed) => completed.toLowerCase() === symbol.toLowerCase(),
  ))
  const [gene, setGene] = useState(genes[0] || '')
  const [hgvs, setHgvs] = useState('')
  const [variants, setVariants] = useState([])
  const [selectedVariants, setSelectedVariants] = useState([])
  const [observations, setObservations] = useState(progress.observaciones || '')
  const [loadingVariants, setLoadingVariants] = useState(false)
  const [searchedGene, setSearchedGene] = useState(false)
  const title = pathology?.name || 'Análisis sin patología preseleccionada'
  const activeGene = nextGene || gene

  function changePathology(event) {
    setPathologyCode(event.target.value)
    setGene(genes[0] || '')
    setHgvs('')
    setVariants([])
    setSelectedVariants([])
    setObservations('')
    setSearchedGene(false)
  }

  async function searchVariants(event) {
    event.preventDefault()
    if (!pathologyCode || !genes.includes(activeGene)) {
      onError('Seleccioná una patología y un gen solicitado para el estudio.')
      return
    }
    setLoadingVariants(true)
    onError('')
    try {
      const { data } = await api.get(`/bioinformatica/estudios/${study.id}/variantes`, {
        params: {
          gen: activeGene,
          codigo_patologia: pathologyCode,
          hgvs_c: hgvs.trim() || undefined,
          limit: 50,
          offset: 0,
        },
      })
      setVariants(data.items.map((variant) => ({ ...variant, gen: activeGene })))
      setSearchedGene(true)
    } catch (failure) {
      onError(errorMessage(failure))
    } finally {
      setLoadingVariants(false)
    }
  }

  function toggleVariant(variant) {
    setSelectedVariants((current) => current.some((item) => sameVariant(item, variant))
      ? current.filter((item) => !sameVariant(item, variant))
      : [...current, variant])
  }

  function submit(event) {
    event.preventDefault()
    onSave(
      pathologyCode,
      activeGene,
      selectedVariants,
      includeSecondaryFindings ? observations.trim() : null,
    ).then((saved) => {
      if (saved) {
        setVariants([])
        setSelectedVariants([])
        setHgvs('')
        setSearchedGene(false)
      }
    })
  }

  return <article className="bioinformatics-pathology-card">
    <div className="bioinformatics-pathology-card-heading">
      <div><h3>{title}</h3>{pathology?.code && <span>{pathology.code}</span>}</div>
      {result && <span className="bioinformatics-status is-complete">Resultado guardado</span>}
    </div>
    {result
      ? <div className="bioinformatics-result-details">
        <p><strong>Diagnóstico:</strong> {result.resultado_diagnostico}</p>
        {(result.variantes_detectadas || []).length > 0 && <ul className="bioinformatics-variant-list">
          {result.variantes_detectadas.map((variant, index) => <li key={`${variant.gen}-${variant.hgvs_c}-${index}`}>
            <strong>{variant.gen}: {variant.hgvs_c}</strong><small>{variant.proteina || 'Sin dato proteico'} · {variant.clasificacion}</small>
          </li>)}
        </ul>}
        {result.observaciones && <p><strong>Observaciones:</strong> {result.observaciones}</p>}
        {result.hallazgos_secundarios?.length > 0 && <p><strong>Hallazgos secundarios:</strong> {result.hallazgos_secundarios.map(displayValue).join(' · ')}</p>}
      </div>
      : <form className="bioinformatics-results-form" onSubmit={submit}>
        {genes.length > 0 && <div className="bioinformatics-requested-genes" aria-label={`Genes incluidos en ${title}`}>
          <strong>Genes incluidos en esta patología</strong>
          <ul>{genes.map((symbol) => <li key={symbol}>{symbol}</li>)}</ul>
        </div>}
        {genes.length > 1 && <div className="bioinformatics-gene-progress" role="status">
          <strong>Progreso de genes: {completedGenes.length} de {genes.length}</strong>
          {completedGenes.length > 0 && <ul>{completedGenes.map((symbol) => {
            const variantsForGene = progress.variants_by_gene?.[symbol] || []
            return <li key={symbol}>
              <span>{symbol}: {variantsForGene.length
                ? variantsForGene.map((variant) => variant.hgvs_c).join(', ')
                : 'analizado, sin variantes detectadas'}</span>
              <CheckCircle2 size={14} aria-label="Gen guardado" />
            </li>
          })}</ul>}
          {nextGene && <p>Ahora analizá <strong>{nextGene}</strong> para poder completar esta patología.</p>}
        </div>}
        {!pathology && <PatologiaSelect
          value={pathologyCode}
          onChange={changePathology}
          required
        />}
        <label htmlFor={`bioinformatics-gene-${study.id}-${pathologyCode || 'new'}`}>Gen permitido para {title}</label>
        <select
          id={`bioinformatics-gene-${study.id}-${pathologyCode || 'new'}`}
          value={activeGene}
          onChange={(event) => { setGene(event.target.value); setVariants([]); setSelectedVariants([]); setSearchedGene(false) }}
          required
          disabled={!genes.length}
        >
          <option value="" disabled>Seleccioná un gen</option>
          {genes.map((symbol) => <option key={symbol} value={symbol} disabled={
            Boolean(nextGene) && symbol.toLowerCase() !== nextGene.toLowerCase()
          }>{symbol}</option>)}
        </select>
        {!genes.length && <p className="bioinformatics-muted">Esta patología no tiene genes registrados en la solicitud.</p>}
        {pathology?.genes === null && <p className="bioinformatics-muted">La solicitud es anterior al registro de genes por patología; se muestran los genes del estudio.</p>}
        <label htmlFor={`bioinformatics-hgvs-${study.id}-${pathologyCode || 'new'}`}>HGVS c (opcional)</label>
        <input
          id={`bioinformatics-hgvs-${study.id}-${pathologyCode || 'new'}`}
          value={hgvs}
          onChange={(event) => setHgvs(event.target.value)}
          maxLength={100}
          placeholder="Ingresá la variante HGVS c"
        />
        <button type="button" className="bioinformatics-primary" disabled={loadingVariants || busy || !pathologyCode || !activeGene} onClick={searchVariants}>
          <Search size={15} aria-hidden="true" />{loadingVariants ? 'Buscando...' : 'Buscar variantes'}
        </button>
        {searchedGene && variants.length === 0 && <p className="bioinformatics-muted">
          No se encontraron variantes para {activeGene}. Guardá este gen para continuar con el siguiente.
        </p>}
        {(variants.length > 0 || selectedVariants.length > 0) && <>
          {selectedVariants.length > 0 && <section>
            <h4>Variantes seleccionadas para {activeGene}</h4>
            <ul className="bioinformatics-variant-list">{selectedVariants.map((variant) => <li key={`${variant.gen}-${variant.hgvs_c}`}>
              <strong>{variant.gen}: {variant.hgvs_c}</strong><small>{variant.proteina || 'Sin dato proteico'} · {variant.clasificacion}</small>
              <button type="button" onClick={() => toggleVariant(variant)}>Quitar</button>
            </li>)}</ul>
          </section>}
          <ul className="bioinformatics-variant-list">{variants.map((variant) => <li key={`${variant.gen}-${variant.hgvs_c}-${variant.id}`}>
            <label><input type="checkbox" checked={selectedVariants.some((item) => sameVariant(item, variant))} onChange={() => toggleVariant(variant)} />
              <span><strong>{variant.gen}: {variant.hgvs_c}</strong><small>{variant.proteina || 'Sin dato proteico'} · {variant.clasificacion}</small></span></label>
          </li>)}</ul>
          <p className="bioinformatics-muted">Seleccionadas: {selectedVariants.length}</p>
        </>}
        {includeSecondaryFindings && <>
          <label htmlFor={`bioinformatics-observations-${study.id}-${pathologyCode || 'new'}`}>Observaciones (opcional)</label>
          <textarea
            id={`bioinformatics-observations-${study.id}-${pathologyCode || 'new'}`}
            value={observations}
            onChange={(event) => setObservations(event.target.value)}
            maxLength={2000}
            rows={4}
            placeholder="Escribí observaciones para esta patología"
          />
        </>}
        <button type="submit" className="bioinformatics-primary" disabled={(!selectedVariants.length && !searchedGene) || !pathologyCode || busy}>
          {busy ? 'Guardando...' : completedGenes.length + 1 < genes.length
            ? `Guardar ${activeGene} y continuar`
            : `Completar resultado de ${title}`}
        </button>
      </form>}
  </article>
}

// EC-14: un reanálisis usa el mismo exoma; el estudio de origen tiene el resultado previo.
function ReanalysisOrigin({ studyId }) {
  return <span>Reanálisis del exoma del estudio <Link to={`/estudios/${studyId}`}>#{studyId}</Link> (sin muestra nueva)</span>
}

function StudyAnalysisPanel({ study, panelRef, busy, onSave, onError }) {
  return <section ref={panelRef} className="bioinformatics-analysis-panel">
    <div className="bioinformatics-section-heading">
      <div><h2>Completar estudio #{study.id}</h2><p>{study.patient_name} · DNI {study.patient_dni}</p>
        {study.original_study_id && <p><ReanalysisOrigin studyId={study.original_study_id} /></p>}</div>
    </div>
    <PatientDetails patient={study.patient} />
    <div className="bioinformatics-pathology-cards">
      {(studyPathologies(study).length ? studyPathologies(study) : [null]).map((pathology) => {
        const results = study.results || []
        const result = pathology
          ? results.find((item) => String(item.codigo_patologia || '').toUpperCase() === pathology.code.toUpperCase())
          : null
        return <PathologyAnalysisCard
          key={`${study.id}-${pathology?.code || 'unassigned'}`}
          study={study}
          pathology={pathology}
          result={result}
          includeSecondaryFindings={Boolean(study.include_secondary_findings)}
          busy={busy}
          onSave={onSave}
          onError={onError}
        />
      })}
    </div>
  </section>
}

function StudyCard({ study, onSelect, actionLabel, disabled, statusLabel, onResendNotification, resending, children }) {
  return <article className="bioinformatics-study-card">
    <div className="bioinformatics-study-card-main">
      <div className="bioinformatics-study-title">
        <span className="bioinformatics-study-icon"><Dna size={18} aria-hidden="true" /></span>
        <div><h3>Estudio #{study.id}</h3><span>{study.patient_name}</span></div>
      </div>
      <span className={`bioinformatics-status ${study.status === BIOINFORMATICS_COMPLETE ? 'is-complete' : ''}`}>{statusLabel}</span>
    </div>
    {study.pompe_urgent && <p className="bioinformatics-urgent" title="Pompe en paciente menor de 4 meses a la fecha de creación del estudio. Priorizar su análisis.">
      <AlertCircle size={15} aria-hidden="true" /><strong>Pompe urgente</strong><span>Priorizar análisis</span>
    </p>}
    <div className="bioinformatics-study-meta">
      {study.patient_dni && <span>Documento: {study.patient_dni}</span>}
      {study.created_at && <span><CalendarDays size={14} aria-hidden="true" />{displayDate(study.created_at)}</span>}
      {study.analyst_id && <span>Bioinformático asignado: #{study.analyst_id}</span>}
      {study.codigo_patologia && <span>Patología: {study.codigo_patologia}</span>}
      {studyGenes(study).length > 0 && <span>Genes solicitados: {studyGenes(study).join(', ')}</span>}
      {study.original_study_id && <ReanalysisOrigin studyId={study.original_study_id} />}
    </div>
    {study.patient && <details className="bioinformatics-details">
      <summary><UserRound size={15} aria-hidden="true" /> Datos del paciente</summary>
      <PatientDetails patient={study.patient} />
    </details>}
    {study.status === BIOINFORMATICS_COMPLETE && <StudyResult study={study} />}
    {children}
    {(onSelect || onResendNotification) && <div className="bioinformatics-study-actions">
      {onResendNotification && <button type="button" disabled={resending} onClick={() => onResendNotification(study)}>
        <Mail size={15} aria-hidden="true" />{resending ? 'Reenviando...' : 'Reenviar aviso'}
      </button>}
      {onSelect && <button type="button" className="bioinformatics-primary" disabled={disabled} onClick={() => onSelect(study)}>{actionLabel}</button>}
    </div>}
  </article>
}

function EmptyState({ children }) {
  return <div className="bioinformatics-empty"><Activity size={25} aria-hidden="true" /><p>{children}</p></div>
}

export default function BioinformaticsDashboard({ session }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const analysisPanelRef = useRef(null)
  const requestedSection = searchParams.get('section') || 'inicio'
  const section = SECTIONS.has(requestedSection) ? requestedSection : 'inicio'
  const [studies, setStudies] = useState([])
  const [history, setHistory] = useState([])
  const [historyQuery, setHistoryQuery] = useState('')
  const [historySearch, setHistorySearch] = useState('')
  const [selectedStudy, setSelectedStudy] = useState(null)
  const [loadingStudies, setLoadingStudies] = useState(true)
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [busy, setBusy] = useState(false)
  const [resendingStudyId, setResendingStudyId] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const availableStudies = useMemo(
    () => studies.filter((study) => study.status === BIOINFORMATICS_AVAILABLE),
    [studies],
  )
  const analyzingStudies = useMemo(
    () => studies.filter((study) => study.status === BIOINFORMATICS_ACTIVE),
    [studies],
  )
  useEffect(() => {
    if (selectedStudy) {
      analysisPanelRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
    }
  }, [selectedStudy])

  const visibleStudies = useMemo(() => {
    const list = section === 'disponibles' ? availableStudies : analyzingStudies
    const query = historyQuery.trim().toLocaleLowerCase()
    if (!query) return list
    return list.filter((study) => [
      study.patient_name,
      study.patient_dni,
      String(study.id),
      study.codigo_patologia,
    ].filter(Boolean).some((value) => String(value).toLocaleLowerCase().includes(query)))
  }, [availableStudies, analyzingStudies, historyQuery, section])

  const loadStudies = useCallback(async (showLoading = false) => {
    if (showLoading) setLoadingStudies(true)
    try {
      setStudies(await fetchBioinformaticsStudies())
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setLoadingStudies(false)
    }
  }, [])

  const loadHistory = useCallback(async (query = '', showLoading = false) => {
    if (showLoading) setLoadingHistory(true)
    try {
      setHistory(await fetchBioinformaticsHistory(query))
      setError('')
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setLoadingHistory(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    fetchBioinformaticsStudies()
      .then((data) => { if (active) setStudies(data) })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
      .finally(() => { if (active) setLoadingStudies(false) })
    fetchBioinformaticsHistory()
      .then((data) => { if (active) setHistory(data) })
      .catch((failure) => { if (active) setError(errorMessage(failure)) })
      .finally(() => { if (active) setLoadingHistory(false) })
    return () => { active = false }
  }, [])

  function navigateTo(nextSection) {
    setSearchParams({ section: nextSection })
    setError('')
    setNotice('')
  }

  async function refresh() {
    setError('')
    await Promise.all([loadStudies(true), loadHistory(historySearch, true)])
  }

  async function startAnalysis(study) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const { data } = await api.patch(`/bioinformatica/estudios/${study.id}/iniciar`)
      const selected = {
        ...study,
        ...data,
        genes: studyGenes(data).length ? studyGenes(data) : studyGenes(study),
      }
      setStudies((current) => current.map((item) => item.id === selected.id ? selected : item))
      setSelectedStudy(selected)
      navigateTo('analisis')
      setNotice(`Estudio #${data.id} asignado para análisis.`)
    } catch (failure) {
      setError(errorMessage(failure))
      await loadStudies()
    } finally {
      setBusy(false)
    }
  }

  function selectStudy(study) {
    const selected = { ...study, genes: studyGenes(study) }
    setSelectedStudy(selected)
    setError('')
    setNotice('')
  }

  async function savePathologyResult(code, gen, selectedVariants, observations) {
    if (!selectedStudy) return false
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const { data } = await api.post(
        `/bioinformatica/estudios/${selectedStudy.id}/resultados`,
        {
          codigo_patologia: code,
          gen,
          variantes: selectedVariants,
          ...(observations ? { observaciones: observations } : {}),
        },
      )
      if (data.status !== BIOINFORMATICS_COMPLETE) {
        // Resultado parcial: quedan patologías pedidas por evaluar en este mismo estudio.
        const merged = {
          ...selectedStudy, ...data,
          genes: studyGenes(data).length ? studyGenes(data) : studyGenes(selectedStudy),
          pathologies: studyPathologies(data).length ? studyPathologies(data) : studyPathologies(selectedStudy),
        }
        setStudies((current) => current.map((item) => item.id === merged.id ? merged : item))
        setSelectedStudy(merged)
        const progress = merged.analysis_progress?.[code.trim().toLowerCase()]
        if (progress) {
          const pathology = studyPathologies(merged).find(
            (item) => item.code.toLowerCase() === code.toLowerCase(),
          )
          const pathologyGenes = pathology?.genes || studyGenes(merged)
          const nextGene = pathologyGenes.find((symbol) =>
            !progress.genes_completed.some(
              (completed) => completed.toLowerCase() === symbol.toLowerCase(),
            ),
          )
          setNotice(`Gen ${gen} guardado para ${code}.${nextGene ? ` Ahora analizá ${nextGene}.` : ''}`)
        } else {
          const remaining = pendingPathologies(merged).map((item) => item.code)
          setNotice(remaining.length
            ? `Patología ${code} completada. Falta analizar: ${remaining.join(', ')}.`
            : `Patología ${code} completada.`)
        }
        return true
      }
      setStudies((current) => current.filter((item) => item.id !== data.id))
      setSelectedStudy(null)
      setNotice(`Resultado del estudio #${data.id} guardado correctamente.`)
      await Promise.all([loadStudies(true), loadHistory(historySearch, true)])
      navigateTo('historial')
      return true
    } catch (failure) {
      setError(errorMessage(failure))
      await loadStudies()
      return false
    } finally {
      setBusy(false)
    }
  }

  async function searchHistory(event) {
    event.preventDefault()
    setHistorySearch(historyQuery)
    await loadHistory(historyQuery, true)
  }

  async function resendResultNotification(study) {
    setResendingStudyId(study.id)
    setError('')
    setNotice('')
    try {
      await api.post(`/bioinformatica/estudios/${study.id}/reenviar-notificacion`)
      setNotice(`Se reenvió el aviso de resultado disponible del estudio #${study.id} al paciente y al médico tratante.`)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setResendingStudyId(null)
    }
  }

  const counts = {
    total: studies.length,
    available: availableStudies.length,
    analyzing: analyzingStudies.length,
    history: history.length,
  }
  const sectionTitles = {
    inicio: ['Inicio / Dashboard', 'Resumen de los estudios guardados para análisis bioinformático.'],
    disponibles: ['Estudios disponibles', 'Estudios del paciente que están en el área de bioinformática.'],
    analisis: ['En análisis', 'Estudios asignados y resultados que se están completando.'],
    historial: ['Historial', 'Estudios previos y resultados almacenados en la base de datos.'],
  }
  const [title, description] = sectionTitles[section]

  return <ClinicalLayout session={session} bioinformaticsCounts={counts} pageLabel={selectedStudy ? `Estudio #${selectedStudy.id}` : null}>
    <main className="bioinformatics-page">
      <header className="bioinformatics-header">
        <div>
          <p className="bioinformatics-eyebrow">ÁREA DE BIOINFORMÁTICA</p>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>
        <button type="button" className="bioinformatics-secondary" onClick={refresh} disabled={loadingStudies || loadingHistory || busy || resendingStudyId !== null}>
          <RefreshCw size={16} aria-hidden="true" />Actualizar
        </button>
      </header>

      {error && <p className="bioinformatics-error" role="alert"><AlertCircle size={17} aria-hidden="true" />{error}</p>}
      {notice && <p className="bioinformatics-notice" role="status"><CheckCircle2 size={17} aria-hidden="true" />{notice}</p>}

      {section === 'inicio' && <section className="bioinformatics-dashboard-content">
        <div className="bioinformatics-stats">
          <button type="button" className="bioinformatics-stat" onClick={() => navigateTo('disponibles')}>
            <span>Estudios disponibles</span><strong>{loadingStudies ? '—' : availableStudies.length}</strong><small>En el área de bioinformática</small>
          </button>
          <button type="button" className="bioinformatics-stat" onClick={() => navigateTo('analisis')}>
            <span>En análisis</span><strong>{loadingStudies ? '—' : analyzingStudies.length}</strong><small>En curso o asignados</small>
          </button>
          <button type="button" className="bioinformatics-stat" onClick={() => navigateTo('historial')}>
            <span>Historial de estudios</span><strong>{loadingHistory ? '—' : history.length}</strong><small>Resultados previos guardados</small>
          </button>
        </div>
        <section className="bioinformatics-section">
          <div className="bioinformatics-section-heading"><div><h2>Estudios de la bandeja</h2><p>Datos actuales de los estudios asociados a cada paciente.</p></div></div>
          {loadingStudies ? <p role="status" className="bioinformatics-empty">Cargando estudios desde la base de datos...</p>
            : studies.length === 0 ? <EmptyState>No hay estudios disponibles ni en análisis.</EmptyState>
              : <div className="bioinformatics-cards">{studies.map((study) => <StudyCard
                key={study.id}
                study={study}
                statusLabel={study.status === BIOINFORMATICS_AVAILABLE ? 'Disponible' : 'En análisis'}
                onSelect={study.status === BIOINFORMATICS_AVAILABLE
                  ? startAnalysis
                  : study.analyst_id === null || sameUserId(study.analyst_id, session.user_id) ? selectStudy : null}
                actionLabel={study.status === BIOINFORMATICS_AVAILABLE ? 'Tomar estudio' : 'Abrir estudio'}
                disabled={busy || (study.status === BIOINFORMATICS_ACTIVE && study.analyst_id !== null && !sameUserId(study.analyst_id, session.user_id))}
              >{selectedStudy?.id === study.id && <StudyAnalysisPanel
                study={selectedStudy}
                panelRef={analysisPanelRef}
                busy={busy}
                onSave={savePathologyResult}
                onError={setError}
              />}</StudyCard>)}</div>}
        </section>
      </section>}

      {(section === 'disponibles' || section === 'analisis') && <section className="bioinformatics-section">
        <div className="bioinformatics-section-heading">
          <div><h2>{section === 'disponibles' ? 'Estudios disponibles' : 'Estudios en análisis'}</h2><p>{visibleStudies.length} registro(s) de la base de datos.</p></div>
          <form className="bioinformatics-filter" onSubmit={(event) => event.preventDefault()}>
            <Search size={16} aria-hidden="true" />
            <label className="bioinformatics-visually-hidden" htmlFor="active-study-search">Filtrar estudios</label>
            <input id="active-study-search" value={historyQuery} onChange={(event) => setHistoryQuery(event.target.value)} placeholder="Buscar por paciente, documento o estudio" />
          </form>
        </div>
        {loadingStudies ? <p role="status" className="bioinformatics-empty">Cargando estudios desde la base de datos...</p>
          : visibleStudies.length === 0 ? <EmptyState>{section === 'disponibles' ? 'No hay estudios disponibles que coincidan con la búsqueda.' : 'No hay estudios en análisis que coincidan con la búsqueda.'}</EmptyState>
            : <div className="bioinformatics-cards">{visibleStudies.map((study) => <StudyCard
              key={study.id}
              study={study}
              statusLabel={study.status === BIOINFORMATICS_AVAILABLE ? 'Disponible' : 'En análisis'}
              onSelect={section === 'disponibles'
                ? startAnalysis
                : study.analyst_id === null || sameUserId(study.analyst_id, session.user_id) ? selectStudy : null}
              actionLabel={section === 'disponibles' ? 'Tomar estudio' : 'Abrir estudio'}
              disabled={busy || (section === 'analisis' && study.analyst_id !== null && !sameUserId(study.analyst_id, session.user_id))}
            >{selectedStudy?.id === study.id && <StudyAnalysisPanel
              study={selectedStudy}
              panelRef={analysisPanelRef}
              busy={busy}
              onSave={savePathologyResult}
              onError={setError}
            />}</StudyCard>)}</div>}
      </section>}

      {section === 'historial' && <section className="bioinformatics-section">
        <div className="bioinformatics-section-heading">
          <div><h2>Historial de estudios</h2><p>Se muestran estudios previos que tienen resultado registrado.</p></div>
          <form className="bioinformatics-filter" onSubmit={searchHistory}>
            <Search size={16} aria-hidden="true" />
            <label className="bioinformatics-visually-hidden" htmlFor="history-search">Buscar en el historial</label>
            <input id="history-search" value={historyQuery} onChange={(event) => setHistoryQuery(event.target.value)} placeholder="Buscar por paciente, documento o estudio" />
            <button type="submit" disabled={loadingHistory}><Search size={15} aria-hidden="true" />Buscar</button>
          </form>
        </div>
        {loadingHistory ? <p role="status" className="bioinformatics-empty">Cargando historial desde la base de datos...</p>
          : history.length === 0 ? <EmptyState>No hay estudios previos con resultados registrados.</EmptyState>
            : <div className="bioinformatics-cards">{history.map((study) => <StudyCard
              key={study.id}
              study={study}
              statusLabel={study.status === BIOINFORMATICS_COMPLETE ? 'Resultado disponible' : study.status}
              onResendNotification={resendResultNotification}
              resending={resendingStudyId === study.id}
              disabled={resendingStudyId !== null}
            />)}</div>}
      </section>}

      {section === 'analisis' && !selectedStudy && !loadingStudies && analyzingStudies.length > 0 && <p className="bioinformatics-selection-hint"><ClipboardList size={16} aria-hidden="true" />Seleccioná un estudio asignado a tu usuario para continuar.</p>}
      {section === 'historial' && <p className="bioinformatics-history-note"><History size={15} aria-hidden="true" />El contenido se obtiene de los registros asociados a cada paciente y estudio.</p>}
    </main>
  </ClinicalLayout>
}
