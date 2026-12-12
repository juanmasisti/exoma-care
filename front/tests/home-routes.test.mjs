import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, Harness, api, setSession, homeFor, createRoot, root, container, dom, calls
const patient = { access_token: 'patient-token', role: 'patient', rol: 'Paciente' }
const PROVISIONAL = 'El portal de tu perfil todavía no está disponible'

before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap; globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot
  bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  Harness = (await server.ssrLoadModule('/tests/harness.jsx')).default
  api = (await server.ssrLoadModule('/src/services/api.js')).api
  setSession = (await server.ssrLoadModule('/src/services/session.js')).setSession
  homeFor = (await server.ssrLoadModule('/src/services/homeRoutes.js')).homeFor
})
after(async () => { await server?.close() })

beforeEach(() => {
  dom = new Window({ url: 'http://localhost:5173/' })
  globalThis.window = dom; globalThis.document = dom.document; globalThis.HTMLElement = dom.HTMLElement
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.append(container); root = createRoot(container)
  calls = []
  api.defaults.adapter = async (config) => {
    calls.push({ url: config.url, method: config.method })
    let data = []
    if (config.url === '/auth/login') data = patient
    else if (config.url === '/auth/change-password') data = {}
    return { data, status: 200, statusText: 'OK', headers: {}, config }
  }
})
afterEach(async () => { await act(async () => { root.unmount(); setSession(null) }); dom.happyDOM.abort(); dom.close() })

async function settle() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 320)) }) }
async function render(path, session) {
  await act(async () => { setSession(session); root.render(React.createElement(Harness, { initialEntries: [path] })) })
  await settle()
}
function location() { return document.querySelector('[data-testid="location"]').textContent }
async function change(item, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLInputElement.prototype, 'value').set.call(item, value)
    item.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })
}
function button(label) {
  const item = [...container.querySelectorAll('button')].find((b) => b.textContent.trim() === label)
  assert.ok(item, `No se encontró botón ${label}`); return item
}

test('homeFor devuelve el inicio de cada rol', () => {
  assert.equal(homeFor('patient'), '/estudios')
  assert.equal(homeFor('treating_physician'), '/medico/pacientes')
  assert.equal(homeFor('lab_administrator'), '/estudios')
  assert.equal(homeFor('bioinformatician'), '/bioinformatica/dashboard')
  assert.equal(homeFor('medical_manager'), '/catalogo/patologias')
  assert.equal(homeFor('super_admin'), '/super-admin/usuarios')
  assert.equal(homeFor('transporter'), '/transporte')
  assert.equal(homeFor(undefined), '/')
})

test('el login del paciente abre Mis estudios', async () => {
  await render('/', null)
  await change(document.getElementById('identifier'), 'paciente@example.test')
  await change(document.getElementById('password'), 'demo-test')
  await act(async () => button('Ingresar al portal').click()); await settle()
  assert.equal(location(), '/estudios')
  assert.ok(!container.textContent.includes(PROVISIONAL))
})

for (const oldPath of ['/portal', '/paciente/dashboard']) {
  test(`el paciente que entra a ${oldPath} termina en Mis estudios`, async () => {
    await render(oldPath, patient)
    assert.equal(location(), '/estudios')
    assert.ok(!container.textContent.includes(PROVISIONAL))
  })
}

test('después de cambiar la clave inicial el paciente va a Mis estudios', async () => {
  await render('/portal', { ...patient, must_change_password: true })
  await change(document.getElementById('new-password'), 'Clave-nueva-123')
  await change(document.getElementById('confirm-password'), 'Clave-nueva-123')
  await act(async () => container.querySelector('button[type="submit"]').click()); await settle()
  assert.ok(calls.some((c) => c.url === '/auth/change-password'))
  assert.equal(location(), '/estudios')
  assert.ok(!container.textContent.includes(PROVISIONAL))
})
