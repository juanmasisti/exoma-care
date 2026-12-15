import { useEffect, useState } from 'react'
import { Dna, Plus, X } from 'lucide-react'
import { searchGenes } from './api.js'
import { selectedGenes } from './genes.js'
import './estudios.css'

const NONE = new Set()

// Patologías, genes a analizar, genes adicionales y hallazgos secundarios de una solicitud de estudio.
// La usan la nueva solicitud, el reanálisis y el alta de paciente con solicitud inicial.
export default function SolicitudGenes({
  catalog, catalogError, codes, onCodesChange, extraGenes, onExtraGenesChange, secondary, onSecondaryChange,
  analyzed = NONE, firstNumber = 2, pathologiesOptional = false, idPrefix = 'est',
  showPathologies = true, embedded = false, emptyHint,
}) {
  const [geneInput, setGeneInput] = useState('')
  const [suggestions, setSuggestions] = useState([])
  const [geneNotice, setGeneNotice] = useState('')
  const { catalogGenes, skippedGenes, extras, totalGenes } = selectedGenes({ catalog, codes, extraGenes, analyzed })

  useEffect(() => {
    const term = geneInput.trim()
    let active = true
    const timer = setTimeout(() => {
      if (term.length < 2) { setSuggestions([]); return }
      searchGenes(term).then((data) => { if (active) setSuggestions(data.slice(0, 12)) }).catch(() => { if (active) setSuggestions([]) })
    }, 250)
    return () => { active = false; clearTimeout(timer) }
  }, [geneInput])

  function toggleCode(code) { onCodesChange(codes.includes(code) ? codes.filter((item) => item !== code) : [...codes, code]) }
  function addGene(symbol) {
    const value = symbol.trim().toUpperCase()
    if (!value) return
    if (analyzed.has(value)) { setGeneNotice(`${value} ya se analizó en este exoma.`); return }
    setGeneNotice('')
    if (!extraGenes.includes(value)) onExtraGenesChange([...extraGenes, value])
    setGeneInput(''); setSuggestions([])
  }

  const genesNumber = showPathologies ? firstNumber + 1 : firstNumber
  return <div className={embedded ? 'est-page est-embedded' : undefined} style={embedded ? undefined : { display: 'contents' }}>
    {showPathologies && <section className="est-card" aria-labelledby={`${idPrefix}-path-title`}>
      <h2 id={`${idPrefix}-path-title`}>{firstNumber}. Patologías sospechadas{pathologiesOptional && ' (opcional)'}</h2>
      {catalogError ? <div role="alert" className="est-error"><p>{catalogError}</p></div>
        : !catalog ? <p role="status" className="est-loading">Cargando catálogo...</p>
          : <fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="est-sr-only">Patologías</legend><div className="est-options">
            {catalog.map((item) => <label key={item.code} className={`est-option ${codes.includes(item.code) ? 'est-selected' : ''}`}>
              <input type="checkbox" checked={codes.includes(item.code)} onChange={() => toggleCode(item.code)} />
              <span><strong>{item.name}</strong><small>{item.genes.length ? item.genes.join(', ') : 'Sin genes asociados'}</small></span>
            </label>)}
          </div></fieldset>}
    </section>}

    <section className="est-card" aria-labelledby={`${idPrefix}-genes-title`}>
      <h2 id={`${idPrefix}-genes-title`}>{genesNumber}. Genes a analizar</h2>
      {skippedGenes.length > 0 && <p className="est-help">No se incluyen porque ya se analizaron: {skippedGenes.join(', ')}.</p>}
      {totalGenes === 0 ? <p className="est-help">{emptyHint ?? (pathologiesOptional ? 'Elegí una patología o agregá al menos un gen que no se haya analizado.' : 'Elegí al menos una patología con genes asociados.')}</p>
        : <ul className="est-chips" aria-label="Genes seleccionados">
          {catalogGenes.map((gene) => <li key={gene} className="est-chip est-chip-catalog"><Dna size={12} aria-hidden="true" />{gene}
            {extraGenes.includes(gene) && <>
              <small>Compartido entre patologías</small>
              <button type="button" aria-label={`Quitar ${gene} como gen compartido`} onClick={() => onExtraGenesChange(extraGenes.filter((item) => item !== gene))}><X size={13} aria-hidden="true" /></button>
            </>}
          </li>)}
          {extras.map((gene) => <li key={gene} className="est-chip">{gene}<button type="button" aria-label={`Quitar ${gene}`} onClick={() => onExtraGenesChange(extraGenes.filter((item) => item !== gene))}><X size={13} aria-hidden="true" /></button></li>)}
        </ul>}
      <h3>Agregar genes adicionales</h3>
      <label htmlFor={`${idPrefix}-gene-input`}>Símbolo del gen</label>
      <div style={{ display: 'flex', gap: 8 }}>
        <input id={`${idPrefix}-gene-input`} value={geneInput} maxLength={50} placeholder="Ej. NOTCH3, GLA, GAA" autoComplete="off" onChange={(event) => setGeneInput(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addGene(geneInput) } }} />
        <button type="button" onClick={() => addGene(geneInput)} disabled={!geneInput.trim()}><Plus size={14} aria-hidden="true" />Agregar</button>
      </div>
      {geneNotice && <p className="est-help" role="alert" style={{ color: '#9f1239' }}>{geneNotice}</p>}
      {suggestions.length > 0 && <ul className="est-suggestions" aria-label="Sugerencias de genes">{suggestions.map((symbol) => <li key={symbol}><button type="button" disabled={analyzed.has(symbol)} title={analyzed.has(symbol) ? 'Ya analizado en este exoma' : undefined} onClick={() => addGene(symbol)}>{symbol}</button></li>)}</ul>}
      <p className="est-help">El gen se valida contra Apigen al crear la solicitud; un mismo gen no se repite aunque pertenezca a varias patologías. Los genes agregados manualmente se aplican a todas las patologías.</p>
      <label className={`est-option ${secondary ? 'est-selected' : ''}`} style={{ marginTop: 16 }}>
        <input type="checkbox" checked={secondary} onChange={(event) => onSecondaryChange(event.target.checked)} />
        <span><strong>Incluir búsqueda de hallazgos secundarios</strong><small>No modifica el precio del presupuesto.</small></span>
      </label>
    </section>
  </div>
}
