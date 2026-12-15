// Tiempos en logística (pregunta 5) y botón "Actualizar datos" (solo super admin) en Indicadores.
import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, api, createRoot, Harness, setSession, root, container, dom, calls, falla

const gerente = { access_token: 'test-token', role: 'medical_manager', rol: 'Gerente' }
const superAdmin = { access_token: 'test-token', role: 'super_admin', rol: 'Super admin' }
const TIEMPOS = [
  { etapa: 1, nombre: 'Pago → turno', promedio_horas: 36, tramos: 2, cuello_de_botella: false },
  { etapa: 2, nombre: 'Turno → extracción', promedio_horas: 170, tramos: 1, cuello_de_botella: true },
]

before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap; globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot
  bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  Harness = (await server.ssrLoadModule('/tests/harness.jsx')).default
  api = (await server.ssrLoadModule('/src/services/api.js')).api
  setSession = (await server.ssrLoadModule('/src/services/session.js')).setSession
})
after(async () => { await server?.close() })

beforeEach(() => {
  dom = new Window({ url: 'http://localhost:5173/' })
  globalThis.window = dom; globalThis.document = dom.document; globalThis.HTMLElement = dom.HTMLElement; globalThis.Element = dom.Element
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.append(container); root = createRoot(container)
  calls = []
  falla = false
  api.defaults.adapter = async (config) => {
    calls.push({ method: config.method, url: config.url })
    const nombre = config.url.replace('/indicadores/', '')
    if (nombre === 'actualizar') {
      if (falla) {
        const error = new Error('Request failed')
        error.response = { status: 500, data: { detail: 'No se pudieron actualizar los datos.' } }
        throw error
      }
      return { data: { status: 'ok', finished_at: '2026-12-15T12:00:00', detail: '{}' }, status: 200, statusText: 'OK', headers: {}, config }
    }
    const datos = nombre === 'estado' ? { status: 'ok', finished_at: '2026-12-14T03:00:00', detail: '{}' }
      : nombre === 'provincias' ? [] : nombre === 'resumen' ? {} : nombre === 'tiempos-logisticos' ? TIEMPOS : []
    return { data: datos, status: 200, statusText: 'OK', headers: {}, config }
  }
})
afterEach(async () => { await act(async () => { root.unmount(); setSession(null) }); dom.happyDOM.abort(); dom.close() })

async function render(session) {
  await act(async () => { setSession(session); root.render(React.createElement(Harness, { initialEntries: ['/indicadores'] })) })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)) })
}
const boton = () => [...container.querySelectorAll('button')].find((b) => /Actualizar datos|Actualizando/.test(b.textContent))
const pedidos = (ruta) => calls.filter((c) => c.url === `/indicadores/${ruta}`).length

test('el panel de logística va antes que el de bioinformática y nombra el cuello de botella', async () => {
  await render(gerente)
  const titulos = [...container.querySelectorAll('.ind-panel h2')].map((h) => h.textContent)
  assert.equal(titulos.indexOf('Tiempos en logística') + 1, titulos.indexOf('Tiempos en bioinformática'))
  const panel = container.querySelector('[aria-labelledby="tiempos-logistica"]')
  assert.match(panel.textContent, /Cuello de botella: Turno → extracción, 7,1 días en promedio/)
})

test('el gerente no ve el botón Actualizar datos', async () => {
  await render(gerente)
  assert.equal(boton(), undefined)
})

test('el super admin actualiza: corre el ETL, cambia la fecha y los paneles vuelven a pedir sus datos', async () => {
  await render(superAdmin)
  assert.equal(pedidos('tiempos-logisticos'), 1)
  await act(async () => { boton().click(); await new Promise((resolve) => setTimeout(resolve, 200)) })
  assert.deepEqual(calls.filter((c) => c.url === '/indicadores/actualizar').map((c) => c.method), ['post'])
  assert.equal(pedidos('tiempos-logisticos'), 2)
  assert.equal(pedidos('resumen'), 2)
  assert.match(container.textContent, /Datos actualizados al 15\/12\/2026/)
})

test('si falla la actualización lo avisa y deja los datos anteriores', async () => {
  falla = true
  await render(superAdmin)
  await act(async () => { boton().click(); await new Promise((resolve) => setTimeout(resolve, 200)) })
  assert.match(container.querySelector('[role="alert"]').textContent, /No se pudieron actualizar los datos/)
  assert.equal(pedidos('tiempos-logisticos'), 1)
  assert.equal(boton().disabled, false)
})
