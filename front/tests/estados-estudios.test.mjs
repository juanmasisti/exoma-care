import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, Harness, api, setSession, root, container, dom, createRoot
let requests, samples, resampleRejected

const study = {
  id: 7, patient_id: 1, patient_name: 'Paciente Demo', physician_id: 10, status: 'listo_para_retirar',
  include_secondary_findings: false, created_at: '2026-12-01T15:00:00Z', pathologies: [], gene_count: 1,
  original_study_id: null, is_reanalysis: false,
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
  resampleRejected = null
  samples = [{ id: 11, status: 'ready_for_pickup', is_current: true, volume_ml: 3.5 }]
  api.defaults.adapter = async (config) => {
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    requests.push({ method: config.method, url: config.url, body })
    let data
    if (config.method === 'get' && config.url === '/solicitudes-estudio') data = [study]
    else if (config.method === 'get' && config.url === '/solicitudes-estudio/7/muestras') data = samples
    else if (config.method === 'patch' && config.url === '/solicitudes-estudio/7/muestras/11/estado') {
      samples = samples.map((s) => (s.id === 11 ? { ...s, status: body.status, is_current: body.status !== 'discarded' } : s))
      data = samples[0]
    } else if (config.method === 'patch' && config.url === '/solicitudes-estudio/7/estado') {
      data = { ...study, status: body.status }
    } else if (config.method === 'post' && config.url === '/solicitudes-estudio/7/muestras/remuestreo') {
      if (resampleRejected) {
        const failure = new Error('Conflict')
        failure.response = { status: 409, data: { detail: resampleRejected } }
        throw failure
      }
      samples = samples.map((s) => (s.is_current ? { ...s, status: 'discarded', is_current: false } : s))
      data = { study_id: 7, study_status: 'requiere_remuestreo' }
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

async function change(element, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLSelectElement.prototype, 'value').set.call(element, value)
    element.dispatchEvent(new dom.Event('change', { bubbles: true }))
  })
}

const button = (text) => [...container.querySelectorAll('button')].find((b) => b.textContent.includes(text))

test('administración cambia el estado de la muestra sin tocar el del estudio', async () => {
  setSession({ access_token: 'test-token', role: 'lab_administrator', user_id: 20 })
  await act(async () => root.render(
    React.createElement(Harness, { initialEntries: ['/administrativo/estados-estudios'] })))
  await settle()

  await change(document.getElementById('study-status-study'), '7')
  await settle()
  assert.match(container.textContent, /Estado de la muestra/)
  assert.match(container.textContent, /#11 — Lista para retirar · vigente/)
  assert.equal(button('Guardar estado de muestra').disabled, true)

  await change(document.getElementById('sample-status-value'), 'received')
  assert.equal(button('Guardar estado de muestra').disabled, false)
  await act(async () => button('Guardar estado de muestra').click())
  await settle()

  const patch = requests.find((r) => r.method === 'patch' && r.url.endsWith('/muestras/11/estado'))
  assert.deepEqual(patch.body, { status: 'received' })
  assert.equal(requests.some((r) => r.method === 'patch' && r.url.endsWith('/7/estado')), false)
  assert.match(container.textContent, /La muestra #11 ahora está "Recibida en laboratorio central"/)
})


async function openStudy() {
  setSession({ access_token: 'test-token', role: 'lab_administrator', user_id: 20 })
  await act(async () => root.render(
    React.createElement(Harness, { initialEntries: ['/administrativo/estados-estudios'] })))
  await settle()
  await change(document.getElementById('study-status-study'), '7')
  await settle()
}

async function typeReason(value) {
  const textarea = document.getElementById('quality-resample-reason')
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLTextAreaElement.prototype, 'value').set.call(textarea, value)
    textarea.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })
}

test('administración pide el remuestreo por falta de calidad con un motivo', async () => {
  await openStudy()
  await act(async () => button('Pedir remuestreo por falta de calidad').click())
  assert.equal(button('Confirmar remuestreo').disabled, true)  // sin motivo no se puede confirmar
  await typeReason('  ADN degradado  ')
  await act(async () => button('Confirmar remuestreo').click())
  await settle()

  const post = requests.find((r) => r.method === 'post')
  assert.equal(post.url, '/solicitudes-estudio/7/muestras/remuestreo')
  assert.deepEqual(post.body, { motivo: 'ADN degradado' })
  assert.match(container.textContent, /Se pidió el remuestreo/)
  assert.match(container.textContent, /#7 — Paciente Demo — Requiere remuestreo/)
  assert.match(container.textContent, /#11 — Descartada/)
  // La muestra ya no está vigente: no se puede volver a pedir.
  assert.equal(button('Pedir remuestreo por falta de calidad'), undefined)
})

test('en lote o con el transportista no se ofrece el remuestreo', async () => {
  for (const status of ['in_sample_set', 'with_transporter']) {
    samples = [{ id: 11, status, is_current: true, volume_ml: 3.5 }]
    await openStudy()
    assert.match(container.textContent, /Estado de la muestra/)
    assert.equal(button('Pedir remuestreo por falta de calidad'), undefined)
    await act(async () => { root.unmount() })
    root = createRoot(container)
  }
})

test('si el back rechaza el remuestreo se muestra el motivo y el estudio no cambia', async () => {
  resampleRejected = 'No se puede remuestrear una muestra en estado in_sample_set.'
  await openStudy()
  await act(async () => button('Pedir remuestreo por falta de calidad').click())
  await typeReason('ADN degradado')
  await act(async () => button('Confirmar remuestreo').click())
  await settle()
  assert.match(container.textContent, /No se puede remuestrear una muestra en estado in_sample_set/)
  assert.match(container.textContent, /#7 — Paciente Demo — Listo para retirar/)
})
