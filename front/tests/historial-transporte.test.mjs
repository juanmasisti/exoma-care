// Historial de la orden del día (decisión 021): panel del administrativo y app del transportista.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buenosAiresRoute, button, calls, choose, click, container, fake, render, summary, transporter } from './transportista-setup.mjs'

const STAFF_ENTRY = { id: 9, at: '2026-11-02T10:15:00-03:00', entity: 'route_stops', entity_id: 71, action: 'update',
  changes: { picked_up_at: [null, '2026-11-02T13:15:00+00:00'] }, actor_name: 'Ana Pérez', reason: null }
const auditCalls = () => calls.filter((c) => c.url.startsWith('/audit/')).map((c) => c.url)
const panel = () => container.querySelector('section.historial')

test('en Órdenes del día el historial se pide recién al abrirlo y muestra campos y quién', async () => {
  fake.routes['2026-11-02'] = [summary(buenosAiresRoute())]
  fake.audit = [STAFF_ENTRY]
  await render('/administrativo/ordenes-del-dia')
  assert.deepEqual(auditCalls(), [])
  await click(button('Ver historial'))
  assert.deepEqual(auditCalls(), ['/audit/daily_routes/7'])
  assert.match(panel().textContent, /Parada: modificación \(Parada 71\)/)
  // El back guarda en UTC (13:15): se muestra en hora de Argentina.
  assert.match(panel().textContent, /picked_up_at: — → 2\/11\/2026,? 10:15 h/)
  assert.equal(panel().querySelector('h3').textContent, 'Historial de la orden de Buenos Aires')
  assert.match(panel().textContent, /Por Ana Pérez/)
  await click(button('Ocultar historial'))
  assert.equal(panel() === null, true)
})

test('la app del transportista ofrece el historial del recorrido', async () => {
  fake.routes['2026-11-02'] = [summary(fake.route)]
  await render('/transporte', transporter)
  await choose(container.querySelector('#transporte-province'), '1')
  await click(button('Ver historial'))
  assert.deepEqual(auditCalls(), ['/audit/daily_routes/7'])
  assert.match(panel().textContent, /Todavía no hay cambios registrados\./)
})
