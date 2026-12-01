// Historial del lote (decisión 021): el lote y sus muestras, con el estado y quién lo hizo.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { calls, click, container, fake, render } from './lotes-setup.mjs'

test('el detalle del lote muestra su historial con el lote y sus muestras', async () => {
  fake.audit = [
    { id: 1, at: '2026-11-18T09:00:00-03:00', entity: 'sample_set_items', entity_id: 9, action: 'create',
      changes: { id: [null, 9], sample_set_id: [null, 3], sample_id: [null, 21], slot: [null, 1] }, actor_name: 'Sistema', reason: null },
    { id: 2, at: '2026-11-19T11:15:00-03:00', entity: 'sample_sets', entity_id: 3, action: 'update',
      changes: { status: ['assembling', 'closed'] }, actor_name: 'Sistema', reason: null },
  ]
  await render('/administrativo/lotes/3')
  assert.ok(calls.some((c) => c.url === '/audit/sample_sets/3'))
  const panel = container.querySelector('section.historial')
  assert.equal(panel.querySelector('h2').textContent, 'Historial del lote')
  assert.equal(panel.getAttribute('aria-labelledby'), panel.querySelector('h2').id)
  assert.deepEqual([...panel.querySelectorAll('strong')].map((item) => item.textContent),
    ['Muestra del lote: alta (Muestra del lote 9)', 'Lote cerrado (Lote 3)'])
  assert.match(panel.textContent, /sample_set_id: 3 · sample_id: 21 · slot: 1/)
  // El estado ya está en el título: no se repite en el detalle.
  assert.doesNotMatch(panel.textContent, /status:/)
  assert.match(panel.textContent, /Por Sistema/)
})

test('si falla el historial del lote, el lote se sigue viendo y se puede reintentar', async () => {
  fake.auditDown = true
  await render('/administrativo/lotes/3')
  // `.historial-error`: el bloque de envío también avisa su propio error en este doble.
  assert.match(container.querySelector('.historial-error[role="alert"]').textContent, /No se pudo cargar el historial\./)
  assert.match(container.textContent, /Datos del lote/)
  fake.auditDown = false
  await click([...container.querySelectorAll('button')].find((b) => b.textContent === 'Reintentar historial'))
  assert.equal(container.querySelector('.historial-error') === null, true)
  assert.match(container.querySelector('section.historial').textContent, /Todavía no hay cambios registrados\./)
})
