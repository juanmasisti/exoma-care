import { api } from '../../../services/api.js'
import { dateLabel, timeLabel } from '../turnos/fecha.js'

export async function getHistory(entity, id) {
  const { data } = await api.get(`/audit/${entity}/${id}`)
  return data
}

// Textos de las tablas y estados que muestran las pantallas (las claves las define el back, decisión 021).
const ENTITY = {
  appointments: 'Turno', daily_routes: 'Orden del día', route_stops: 'Parada', sample_sets: 'Lote',
  sample_set_items: 'Muestra del lote',
}
const STATUS = {
  appointments: { booked: 'Turno reservado', cancelled: 'Turno cancelado', attended: 'Asistió al turno', absent: 'No asistió al turno' },
  daily_routes: { pending: 'Orden pendiente', arrived: 'Llegada al laboratorio central' },
  sample_sets: { assembling: 'Lote armándose', closed: 'Lote cerrado', awaiting_pickup: 'Lote esperando el retiro',
    in_transit_to_sequencing_lab: 'Lote en viaje al laboratorio de análisis' },
}
const ACTION = { create: 'alta', update: 'modificación', delete: 'baja' }
// Valores de fecha y hora con zona (el back guarda en UTC): se muestran en hora de Argentina.
const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/
const ARGENTINA = new Intl.DateTimeFormat('es-AR', { timeZone: 'America/Argentina/Buenos_Aires', day: 'numeric', month: 'numeric',
  year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

export const when = (iso) => `${dateLabel(iso)}, ${timeLabel(iso)}`
const statusText = (entity, status) => STATUS[entity]?.[status]
function value(raw) {
  if (raw === null || raw === undefined) return '—'
  if (typeof raw === 'string' && ISO_WITH_ZONE.test(raw)) return `${ARGENTINA.format(new Date(raw))} h`
  return String(raw)
}

// El paciente recibe solo el cambio de estado (`to_status`); el personal, todos los campos y quién lo hizo.
export function historyItem(entry) {
  // Un estado que el front no conoce no se muestra con su clave interna.
  if ('to_status' in entry) return { at: entry.at, title: statusText(entry.entity, entry.to_status) ?? 'Cambio de estado' }
  const entity = ENTITY[entry.entity] ?? entry.entity
  const status = entry.changes.status
  const statusTitle = status && statusText(entry.entity, status[1])
  // El estado ya está en el título: en el detalle quedan los demás campos.
  const fields = Object.entries(entry.changes).filter(([field]) => !(statusTitle && field === 'status')
    && (entry.action === 'update' || field !== 'id'))
  const detail = entry.action === 'update'
    ? fields.map(([field, [before, after]]) => `${field}: ${value(before)} → ${value(after)}`).join(' · ')
    : fields.map(([field, values]) => `${field}: ${value(entry.action === 'create' ? values[1] : values[0])}`).join(' · ')
  return { id: entry.id, at: entry.at, title: `${statusTitle ?? `${entity}: ${ACTION[entry.action] ?? entry.action}`} (${entity} ${entry.entity_id})`,
    detail, actor: entry.actor_name, reason: entry.reason }
}
