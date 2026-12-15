import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, Harness, api, setSession, root, container, dom, createRoot
let requests, currentStudy

const traveling = {
  id: 7, status: 'en_viaje_a_corea', patient_id: 1, patient_name: 'Paciente Demo', physician_id: 10,
  include_secondary_findings: false, created_at: '2026-12-01T15:00:00Z',
  pathologies: [{ code: 'FABRY', name: 'Enfermedad de Fabry' }],
  genes: [{ symbol: 'GLA', origin: 'catalogo' }], gene_count: 1,
  original_study_id: null, is_reanalysis: false, result: null,
  estimated_budget: null, budget: null, coverage: null, operations: [], reanalyses: [],
  analyzed_genes: [], data_received_at: null, data_received_by_user_id: null,
}

before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap
  globalThis.document = bootstrap.document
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
  globalThis.window = dom
  globalThis.document = dom.document
  globalThis.HTMLElement = dom.HTMLElement
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div')
  document.body.append(container)
  root = createRoot(container)
  requests = []
  currentStudy = { ...traveling }
  api.defaults.adapter = async (config) => {
    requests.push({ url: config.url, method: config.method })
    let data
    if (config.method === 'post' && config.url.endsWith('/solicitudes-estudio/7/recepcion-datos')) {
      currentStudy = {
        ...traveling, status: 'en_area_bioinformatica',
        data_received_at: '2026-12-11T18:00:00Z', data_received_by_user_id: 20,
      }
      data = currentStudy
    } else if (config.method === 'get' && config.url.endsWith('/solicitudes-estudio/7')) {
      data = currentStudy
    } else {
      throw new Error(`Petición inesperada: ${config.method} ${config.url}`)
    }
    return { data, status: 200, statusText: 'OK', headers: {}, config }
  }
})

afterEach(async () => {
  await act(async () => { root.unmount(); setSession(null) })
  dom.happyDOM.abort()
  dom.close()
})

async function settle() {
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)) })
}

const button = (text) => [...container.querySelectorAll('button')].find((b) => b.textContent.includes(text))

async function renderAs(role) {
  setSession({ access_token: 'test-token', role, user_id: 20 })
  await act(async () => root.render(React.createElement(Harness, { initialEntries: ['/estudios/7'] })))
  await settle()
}

test('administración registra la recepción con confirmación y ve fecha y responsable', async () => {
  await renderAs('lab_administrator')
  assert.match(container.textContent, /En viaje/)
  assert.equal(button('Registrar recepción de datos') !== undefined, true)
  assert.equal(requests.filter((r) => r.url.endsWith('/recepcion-datos')).length, 0)

  await act(async () => button('Registrar recepción de datos').click())
  assert.match(container.textContent, /datos de secuenciación recibidos del estudio/)
  assert.match(container.textContent, /#7/)

  await act(async () => button('Confirmar recepción').click())
  await settle()
  assert.equal(requests.filter((r) => r.method === 'post' && r.url.endsWith('/recepcion-datos')).length, 1)
  assert.match(container.textContent, /En bioinformática/)
  assert.match(container.textContent, /Datos recibidos/)
  assert.match(container.textContent, /registrado por usuario #20/)
})

test('el paciente ve el estudio en viaje pero no la acción de recepción', async () => {
  await renderAs('patient')
  assert.match(container.textContent, /En viaje/)
  assert.equal(button('Registrar recepción de datos'), undefined)
  assert.match(container.textContent, /Administración tiene que registrar la recepción/)
})
