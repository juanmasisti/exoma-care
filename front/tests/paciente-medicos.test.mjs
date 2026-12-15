// Mis médicos: el paciente da y quita acceso a su historia clínica.
import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, Harness, api, setSession, root, container, dom, createRoot
let requests, physicians, failRevoke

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
  failRevoke = null
  physicians = [
    { id: 1, name: 'María Gómez', specialty: 'Genética', license_number: 'MN 1234', access: 'creator' },
    { id: 2, name: 'Juan Pérez', specialty: null, license_number: null, access: 'none' },
    { id: 3, name: 'Ana Ruiz', specialty: 'Clínica', license_number: null, access: 'granted' },
  ]
  api.defaults.adapter = async (config) => {
    requests.push({ method: config.method, url: config.url })
    if (config.method === 'get' && config.url === '/paciente/medicos') {
      return { data: physicians, status: 200, statusText: 'OK', headers: {}, config }
    }
    if (config.method === 'delete' && failRevoke) {
      const failure = new Error('Conflict')
      failure.response = { status: 409, data: { detail: failRevoke } }
      throw failure
    }
    if (['put', 'delete'].includes(config.method) && /^\/paciente\/medicos\/\d+$/.test(config.url)) {
      const id = Number(config.url.split('/').at(-1))
      physicians = physicians.map((item) => (item.id === id ? { ...item, access: config.method === 'put' ? 'granted' : 'none' } : item))
      return { data: '', status: 204, statusText: 'No Content', headers: {}, config }
    }
    throw new Error(`Petición inesperada: ${config.method} ${config.url}`)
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

async function render() {
  setSession({ access_token: 'test-token', role: 'patient', user_id: 6 })
  await act(async () => root.render(React.createElement(Harness, { initialEntries: ['/paciente/medicos'] })))
  await settle()
}

const card = (name) => [...container.querySelectorAll('.turnos-list li')].find((li) => li.textContent.includes(name))
const cardButton = (name) => card(name)?.querySelector('button')

test('lista los médicos con su acceso y aparece en el menú del paciente', async () => {
  await render()
  assert.equal(container.querySelector('h1').textContent, 'Mis médicos')
  assert.equal(container.querySelector('nav a[href="/paciente/medicos"]').className, 'clinical-nav-active')
  assert.match(card('María Gómez').textContent, /Te dio de alta/)
  assert.match(card('María Gómez').textContent, /Genética · Matrícula MN 1234/)
  assert.equal(cardButton('María Gómez'), null)  // al creador no se le puede quitar el acceso
  assert.equal(cardButton('Juan Pérez').textContent, 'Dar acceso')
  assert.equal(cardButton('Ana Ruiz').textContent, 'Quitar acceso')
})

test('dar y quitar acceso llama al back y actualiza la lista', async () => {
  await render()
  await act(async () => cardButton('Juan Pérez').click())
  await settle()
  assert.deepEqual(requests.at(-2), { method: 'put', url: '/paciente/medicos/2' })
  assert.match(card('Juan Pérez').textContent, /Con acceso/)
  assert.match(container.querySelector('main [role="status"]').textContent, /Juan Pérez ya puede ver y editar tu historia clínica/)

  await act(async () => cardButton('Ana Ruiz').click())
  await settle()
  assert.deepEqual(requests.at(-2), { method: 'delete', url: '/paciente/medicos/3' })
  assert.match(card('Ana Ruiz').textContent, /Sin acceso/)
  assert.equal(cardButton('Ana Ruiz').textContent, 'Dar acceso')
})

test('si el back rechaza el cambio se muestra el motivo y la lista no cambia', async () => {
  failRevoke = 'No podés quitarle el acceso al médico que te dio de alta.'
  await render()
  await act(async () => cardButton('Ana Ruiz').click())
  await settle()
  assert.match(container.querySelector('main [role="alert"]').textContent, /No podés quitarle el acceso/)
  assert.match(card('Ana Ruiz').textContent, /Con acceso/)
})

test('una ficha sin creador avisa que hoy la ven todos y permite elegir médicos', async () => {
  physicians = physicians.filter((item) => item.access !== 'creator').map((item) => ({ ...item, access: 'open' }))
  await render()
  assert.match(container.textContent, /hoy la pueden ver todos los médicos/)
  assert.match(card('Ana Ruiz').textContent, /Puede acceder/)
  await act(async () => cardButton('Ana Ruiz').click())
  await settle()
  assert.deepEqual(requests.slice(-2), [{ method: 'put', url: '/paciente/medicos/3' }, { method: 'get', url: '/paciente/medicos' }])
  assert.match(card('Ana Ruiz').textContent, /Con acceso/)
})
