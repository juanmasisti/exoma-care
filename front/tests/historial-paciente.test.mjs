// Historial del paciente (decisión 021): turno en Día de extracción y fechas de cada etapa en Seguimiento.
import assert from 'node:assert/strict'
import { mock, test } from 'node:test'
import { act } from 'react'
import { BEFORE_APPOINTMENT, button, calls, container, fake, render, settle, tracking } from './turnos-setup.mjs'

const panel = (title) => [...container.querySelectorAll('section.historial')].find((section) =>
  section.querySelector('h2, h3').textContent === title) ?? null
const items = (title) => [...panel(title).querySelectorAll('li')].map((li) => li.querySelector('strong').textContent)
// Comparaciones con booleanos: si fallan, assert no intenta imprimir un nodo de happy-dom (se queda sin memoria).
const missing = (element) => element === null

test('Día de extracción muestra el historial del turno con fecha y sin quién lo hizo', async () => {
  fake.booked = true
  fake.audit = [{ at: '2026-11-03T15:20:00-03:00', entity: 'appointments', action: 'create', from_status: null, to_status: 'booked' }]
  await render('/paciente/estudios/7/turno')
  assert.ok(calls.some((c) => c.url === '/audit/appointments/55'))
  assert.deepEqual(items('Historial del turno'), ['Turno reservado'])
  assert.match(panel('Historial del turno').textContent, /martes, 3 de noviembre de 2026, 15:20 h/)
})

test('un estado que el front no conoce no muestra su clave interna', async () => {
  fake.booked = true
  fake.audit = [{ at: '2026-11-03T15:20:00-03:00', entity: 'appointments', action: 'update', from_status: 'booked', to_status: 'otro' }]
  await render('/paciente/estudios/7/turno')
  assert.deepEqual(items('Historial del turno'), ['Cambio de estado'])
})

test('si el back rechaza la cancelación, el historial del turno se vuelve a pedir', async () => {
  mock.timers.setTime(BEFORE_APPOINTMENT)
  fake.booked = true
  fake.cancelRejected = true
  await render('/paciente/estudios/7/turno')
  const before = calls.filter((c) => c.url === '/audit/appointments/55').length
  await act(async () => button('Cancelar turno').click())
  await act(async () => button('Sí, cancelar turno').click()); await settle()
  assert.equal(calls.filter((c) => c.url === '/audit/appointments/55').length, before + 1)
})

test('sin cambios registrados el historial lo dice', async () => {
  fake.booked = true
  await render('/paciente/estudios/7/turno')
  assert.match(panel('Historial del turno').textContent, /Todavía no hay cambios registrados\./)
})

test('si falla el historial, el turno se sigue viendo y el historial se puede reintentar', async () => {
  fake.booked = true
  fake.auditDown = true
  await render('/paciente/estudios/7/turno')
  assert.equal(container.querySelector('main [role="alert"]')?.textContent,
    'No se pudo cargar el historial. Error del servidor.Reintentar historial')
  assert.match(container.textContent, /Tu turno/)
  fake.auditDown = false
  await act(async () => button('Reintentar historial').click()); await settle()
  assert.equal(missing(container.querySelector('main [role="alert"]')), true)
  assert.equal(missing(panel('Historial del turno')), false)
})

test('Seguimiento muestra cada etapa alcanzada con su fecha, en orden', async () => {
  fake.tracking = { ...tracking('to_lab'), stage_dates: { to_lab: '2026-11-05T08:10:00-03:00', ready_for_pickup: '2026-11-04T09:20:00-03:00' } }
  await render('/paciente/estudios/7/seguimiento')
  assert.deepEqual(items('Fechas de tu muestra'), ['Muestra lista para retirar', 'En camino al laboratorio'])
  assert.match(panel('Fechas de tu muestra').textContent, /miércoles, 4 de noviembre de 2026, 09:20 h/)
  assert.equal(calls.some((c) => c.url.startsWith('/audit/')), false)
})

test('Seguimiento sin etapas con fecha explica cuándo aparece la primera', async () => {
  fake.tracking = { ...tracking('extraction'), stage_dates: {} }
  await render('/paciente/estudios/7/seguimiento')
  assert.match(panel('Fechas de tu muestra').textContent, /Todavía no hay fechas: la primera es cuando el centro toma tu muestra/)
})

test('en remuestreo no se muestran fechas de etapas', async () => {
  fake.tracking = { ...tracking('resample'), stage_dates: {} }
  await render('/paciente/estudios/7/seguimiento')
  assert.equal(missing(panel('Fechas de tu muestra')), true)
})
