import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, Harness, api, setSession, createRoot, root, container, dom, calls
const doctor = { access_token: 'doctor-token', role: 'treating_physician', rol: 'Médico' }
const catalog = [
  { code: 'FABRY', name: 'Enfermedad de Fabry', genes: ['GLA'] },
  { code: 'POMPE', name: 'Enfermedad de Pompe', genes: ['GAA'] },
]
const patient = { id: 7, dni: '45000777', first_name: 'Ana', last_name: 'Prueba' }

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
  globalThis.window = dom; globalThis.document = dom.document; globalThis.HTMLElement = dom.HTMLElement
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.append(container); root = createRoot(container)
  calls = []
  api.defaults.adapter = async (config) => {
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    calls.push({ url: config.url, method: config.method, body })
    let data
    if (config.url === '/solicitudes-estudio/catalogo') data = catalog
    else if (config.url === '/solicitudes-estudio/genes') data = ['EXTRA1']
    else if (config.url === '/patients' && config.method === 'get') data = { items: [], total: 0, offset: 0, limit: 20 }
    else if (config.url === '/patients/7') data = patient
    else if (config.url === '/solicitudes-estudio' && config.method === 'post') data = { id: 42 }
    else if (config.url === '/solicitudes-estudio/3') data = { id: 3, patient_id: 7, patient_name: 'Prueba, Ana', analyzed_genes: ['GLA'], status: 'resultado_disponible' }
    else if (config.url === '/solicitudes-estudio/42') throw new Error('detalle fuera del alcance de este test')
    else data = {}
    return { data, status: 200, statusText: 'OK', headers: {}, config }
  }
})
afterEach(async () => { await act(async () => { root.unmount(); setSession(null) }); dom.happyDOM.abort(); dom.close() })

async function settle() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 320)) }) }
async function render(path) {
  await act(async () => { setSession(doctor); root.render(React.createElement(Harness, { initialEntries: [path] })) })
  await settle()
}
function option(name) {
  const label = [...container.querySelectorAll('label.est-option')].find((item) => item.textContent.includes(name))
  assert.ok(label, `No se encontró la opción ${name}`); return label.querySelector('input')
}
function button(label) {
  const item = [...container.querySelectorAll('button')].find((b) => b.textContent.trim() === label)
  assert.ok(item, `No se encontró botón ${label}`); return item
}
async function type(item, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLInputElement.prototype, 'value').set.call(item, value)
    item.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })
}
function selectedGenes() { return [...container.querySelectorAll('[aria-label="Genes seleccionados"] li')].map((li) => li.textContent.trim()) }

test('?paciente=ID precarga al paciente aunque no aparezca en el listado', async () => {
  await render('/estudios/nuevo?paciente=7')
  assert.ok(calls.some((c) => c.url === '/patients/7' && c.method === 'get'))
  assert.match(container.textContent, /Prueba, Ana · DNI 45000777/)
})

test('elegir Fabry suma GLA y la solicitud envía genes adicionales', async () => {
  await render('/estudios/nuevo?paciente=7')
  await act(async () => option('Enfermedad de Fabry').click())
  assert.deepEqual(selectedGenes(), ['GLA'])
  await type(document.getElementById('est-gene-input'), 'extra1')
  await act(async () => button('Agregar').click())
  assert.deepEqual(selectedGenes(), ['GLA', 'EXTRA1'])
  await act(async () => button('Crear solicitud').click()); await settle()
  const sent = calls.find((c) => c.url === '/solicitudes-estudio' && c.method === 'post')
  assert.deepEqual(sent.body, { patient_id: 7, pathology_codes: ['FABRY'], additional_genes: ['EXTRA1'], include_secondary_findings: false })
  assert.equal(document.querySelector('[data-testid="location"]').textContent, '/estudios/42')
})

test('el reanálisis sigue mostrando los genes ya analizados y no los vuelve a pedir', async () => {
  await render('/estudios/3/reanalisis')
  assert.match(container.querySelector('[aria-label="Genes ya analizados"]').textContent, /GLA/)
  await act(async () => option('Enfermedad de Fabry').click())
  assert.deepEqual(selectedGenes(), [])
  assert.match(container.textContent, /No se incluyen porque ya se analizaron: GLA/)
})
