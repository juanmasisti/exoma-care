import { useEffect, useId, useState } from 'react'
import { errorMessage } from '../../../services/api.js'
import LineaDeTiempo from './LineaDeTiempo.jsx'
import { getHistory, historyItem } from './historial.js'

// Historial de un dato de logística (`entity` es la tabla: appointments, daily_routes, sample_sets...).
// `reload` cambia cuando la pantalla sabe que el dato cambió, para volver a pedirlo. Con `folded` arranca cerrado
// y recién pide el historial al abrirlo (en listas, para no hacer un pedido por fila).
export default function HistorialEntidad({ folded = false, ...props }) {
  const [open, setOpen] = useState(!folded)
  const panelId = useId()
  if (!folded) return <Historial {...props} />
  return <div className="historial-folded">
    <button type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
      {open ? 'Ocultar historial' : 'Ver historial'}</button>
    <div id={panelId}>{open && <Historial {...props} />}</div>
  </div>
}

function Historial({ entity, id, title = 'Historial', level, reload }) {
  const [result, setResult] = useState(null)
  const [retry, setRetry] = useState(0)
  const key = `${entity}/${id}`
  const current = result?.key === key ? result : null

  useEffect(() => {
    let active = true
    getHistory(entity, id).then((entries) => { if (active) setResult({ key, items: entries.map(historyItem) }) })
      .catch((failure) => { if (active) setResult({ key, error: errorMessage(failure) }) })
    return () => { active = false }
  }, [entity, id, key, retry, reload])

  if (!current) return <p role="status" className="turnos-loading">Cargando historial...</p>
  if (current.error) return <div role="alert" className="turnos-error historial-error"><p>No se pudo cargar el historial. {current.error}</p>
    <button type="button" onClick={() => { setResult(null); setRetry((n) => n + 1) }}>Reintentar historial</button></div>
  return <LineaDeTiempo title={title} items={current.items} level={level} />
}
