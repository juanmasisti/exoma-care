import { useState } from 'react'
import { errorMessage } from '../../services/api.js'
import { requestQualityResample } from './api.js'

const MAX_REASON = 500

// El laboratorio informa por fuera que la muestra no sirve: se descarta, el estudio vuelve a
// "Requiere remuestreo" y el paciente saca un turno nuevo sin volver a pagar.
export default function RemuestreoCalidad({ study, sample, onDone }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const trimmed = reason.trim()

  async function confirm(event) {
    event.preventDefault()
    if (!trimmed || sending) return
    setSending(true); setError('')
    try {
      const result = await requestQualityResample(study.id, trimmed)
      setOpen(false); setReason('')
      onDone(result)
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setSending(false)
    }
  }

  return <section className="est-inline-form" aria-label="Remuestreo por falta de calidad" style={{ marginTop: 20 }}>
    <h3>Remuestreo por falta de calidad</h3>
    <p className="est-help">Usalo cuando el laboratorio informa que la muestra #{sample.id} no sirve para el análisis.
      La muestra se descarta, el estudio vuelve a «Requiere remuestreo» y el paciente saca un turno nuevo sin volver a pagar.</p>
    {error && <div role="alert" className="est-error"><p>{error}</p></div>}
    {!open ? <div><button type="button" className="est-primary" onClick={() => { setOpen(true); setError('') }}>
      Pedir remuestreo por falta de calidad</button></div>
      : <form onSubmit={confirm}>
        <div>
          <label htmlFor="quality-resample-reason">Motivo informado por el laboratorio</label>
          <textarea id="quality-resample-reason" value={reason} maxLength={MAX_REASON} rows={3} disabled={sending}
            onChange={(event) => setReason(event.target.value)} placeholder="Por ejemplo: ADN degradado" required />
        </div>
        <div>
          <button type="submit" className="est-primary" disabled={!trimmed || sending}>
            {sending ? 'Enviando...' : 'Confirmar remuestreo'}</button>
          <button type="button" onClick={() => { setOpen(false); setReason(''); setError('') }} disabled={sending}>Cancelar</button>
        </div>
      </form>}
  </section>
}
