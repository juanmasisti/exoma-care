import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'
let server, Factura, api, root, container, dom, createRoot
const emitida = { status: 'emitida', tipo: 11, punto_venta: 1, numero: 16739, cae: '86481115343268', vencimiento_cae: '2026-12-11', amount_ars_cents: 50000000, error: null }
const conError = { ...emitida, status: 'error', numero: null, cae: null, vencimiento_cae: null, error: 'ARCA no autorizó la factura.' }
before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap; globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot; bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  Factura = (await server.ssrLoadModule('/src/features/estudios/Factura.jsx')).default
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
const reply = (config, data, status = 200) => ({ data, status, statusText: 'OK', headers: {}, config })
const render = (props) => act(async () => root.render(React.createElement(Factura, { studyId: 1, ...props })))

test('shows issued invoice data', async () => {
  api.defaults.adapter = async config => reply(config, emitida)
  await render({ admin: false })
  assert.match(container.textContent, /00001-00016739/)
  assert.match(container.textContent, /86481115343268/)
  assert.match(container.textContent, /11\/12\/2026/)
  assert.match(container.textContent, /500\.000,00/)
  assert.ok(button('Descargar factura'))
})

test('downloads the PDF as a blob', async () => {
  const requests = []
  api.defaults.adapter = async config => {
    requests.push(config)
    return reply(config, config.url.endsWith('/pdf') ? new Blob(['%PDF'], { type: 'application/pdf' }) : emitida)
  }
  const created = []
  dom.URL.createObjectURL = (blob) => { created.push(blob); return 'blob:factura' }
  dom.URL.revokeObjectURL = () => {}
  await render({ admin: false })
  await act(async () => button('Descargar factura').click())
  const pdf = requests.find(config => config.url.endsWith('/pdf'))
  assert.equal(pdf.responseType, 'blob')
  assert.equal(created.length, 1)
  assert.equal(container.querySelector('[role="alert"]'), null)
})

test('PDF error that arrives as a blob shows the backend detail', async () => {
  api.defaults.adapter = async config => {
    if (!config.url.endsWith('/pdf')) return reply(config, emitida)
    const body = new Blob([JSON.stringify({ detail: 'La factura todavía no fue emitida.' })], { type: 'application/json' })
    return Promise.reject(Object.assign(new Error('409'), { response: reply(config, body, 409) }))
  }
  await render({ admin: false })
  await act(async () => button('Descargar factura').click())
  assert.match(container.querySelector('[role="alert"]').textContent, /todavía no fue emitida/)
})

test('failed invoice shows a warning and only staff can retry', async () => {
  api.defaults.adapter = async config => reply(config, config.method === 'post' ? emitida : conError)
  await render({ admin: false })
  assert.match(container.textContent, /No se pudo emitir/)
  assert.equal(button('Reintentar'), undefined)
  await act(async () => root.unmount()); root = createRoot(container)
  await render({ admin: true })
  await act(async () => button('Reintentar').click())
  assert.match(container.textContent, /86481115343268/)
})

test('study without invoice renders nothing and load errors are shown', async () => {
  api.defaults.adapter = async config => Promise.reject(Object.assign(new Error('404'), { response: reply(config, { detail: 'El estudio todavía no tiene factura.' }, 404) }))
  await render({ admin: true })
  assert.equal(container.textContent, '')
  await act(async () => root.unmount()); root = createRoot(container)
  api.defaults.adapter = async config => Promise.reject(Object.assign(new Error('403'), { response: reply(config, { detail: 'No tenés permiso.' }, 403) }))
  await render({ admin: false })
  assert.match(container.textContent, /No tenés permiso/)
})
