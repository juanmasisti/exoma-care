import { useId } from 'react'
import { when } from './historial.js'
import './historial.css'

// Línea de tiempo de solo lectura: items [{ id?, at, title, detail?, actor?, reason? }] en orden cronológico.
// `level` es el nivel del título, para que encaje en la jerarquía de la pantalla (2 o 3).
export default function LineaDeTiempo({ title, items, level = 2, empty = 'Todavía no hay cambios registrados.' }) {
  const titleId = useId()
  const Heading = level === 3 ? 'h3' : 'h2'
  return <section className="turnos-card historial" aria-labelledby={titleId}>
    <Heading id={titleId}>{title}</Heading>
    {items.length === 0 ? <p className="turnos-empty">{empty}</p>
      : <ol className="historial-list">{items.map((item) => <li key={item.id ?? `${item.at}-${item.title}`}>
        <time dateTime={item.at}>{when(item.at)}</time>
        <strong>{item.title}</strong>
        {item.detail && <p>{item.detail}</p>}
        {item.reason && <p>Motivo: {item.reason}</p>}
        {item.actor && <small>Por {item.actor}</small>}
      </li>)}</ol>}
  </section>
}
