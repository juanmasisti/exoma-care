import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'
let server, Panel, parse, api, root, container, dom, createRoot
const study = { id: 1, status: 'pendiente_pago', is_reanalysis: false }
const quote = { id: 'quote', method: 'efectivo', net_usd_cents: 50000, discount_usd_cents: 0, rate: '1000', ars_cents: 50000000, expires_at: '2099-01-01T00:00:00Z' }
const attempt = { id: 'attempt', method: 'efectivo', status: 'pendiente', quote, issues: [], payments: [] }
before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap; globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot; bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  const module = await server.ssrLoadModule('/src/features/estudios/PaymentPanel.jsx')
  Panel = module.default; parse = (await server.ssrLoadModule('/src/features/estudios/paymentMoney.js')).parsePesos
  api = (await server.ssrLoadModule('/src/services/api.js')).api
})
after(async () => { await server?.close() })
beforeEach(() => {
  dom = new Window({ url: 'http://localhost/estudios/1' })
  globalThis.window = dom; globalThis.document = dom.document; globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.append(container); root = createRoot(container)
})
afterEach(async () => { await act(async () => root.unmount()); dom.close() })
const button = (text) => [...container.querySelectorAll('button')].find(b => b.textContent.includes(text))
const reply = (config, data) => ({ data, status: 200, statusText: 'OK', headers: {}, config })
test('cash stays pending for patient and only staff sees collection controls', async () => {
  api.defaults.adapter = async config => reply(config, config.url === '/cupones' ? [] : [attempt])
  await act(async () => root.render(React.createElement(Panel, { study, patient: true, admin: false })))
  assert.match(container.textContent, /administración/i)
  assert.equal(button('Confirmar cobro'), undefined)
  await act(async () => root.render(React.createElement(Panel, { study, patient: false, admin: true })))
  assert.ok(button('Confirmar cobro'))
  assert.equal(button('Confirmar cobro').disabled, true)
})
test('return URL cannot mark payment confirmed', async () => {
  dom.location.href = 'http://localhost/estudios/1?pago=retorno&status=approved'
  api.defaults.adapter = async config => reply(config, config.url.endsWith('/conciliar') ? attempt : config.url === '/cupones' ? [] : [attempt])
  await act(async () => root.render(React.createElement(Panel, { study, patient: true })))
  assert.doesNotMatch(container.textContent, /Pago confirmado/)
  assert.match(container.textContent, /Pendiente de cobro/)
})
test('ARS input conversion is exact and rejects ambiguous or fractional cents', () => {
  assert.equal(parse('1234,56'), 123456)
  assert.equal(parse('1234.56'), 123456)
  for (const value of ['1.234,56', '-1', '2.001', '', '1e3']) assert.equal(parse(value), null)
})
