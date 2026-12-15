// Paneles de demanda clínica (Juanma) en Indicadores: médicos que más derivan y patologías por rango de edad.
import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, api, createRoot, Harness, setSession, root, container, dom, calls, RANGOS

const gerente = { access_token: 'test-token', role: 'medical_manager', rol: 'Gerente' }
const DEMANDA = {
  'estudios-por-medico': [
    { etiqueta: 'Médico #10', especialidad: 'Genética', estudios: 3, reanalisis: 0 },
    { etiqueta: 'Médico #11', especialidad: 'Pediatría', estudios: 2, reanalisis: 1 },
  ],
  'patologias-por-edad': [
    { codigo: 'FABRY', nombre: 'Fabry', total: 3, edad_0_5: 0, edad_6_11: 1, edad_12_17: 0, edad_18_39: 1,
      edad_40_59: 0, edad_60_mas: 0, edad_sin_informacion: 1 },
    { codigo: 'POMPE', nombre: 'Pompe', total: 1, edad_0_5: 0, edad_6_11: 0, edad_12_17: 0, edad_18_39: 1,
      edad_40_59: 0, edad_60_mas: 0, edad_sin_informacion: 0 },
  ],
}
let respuestas

before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap; globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot
  bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  Harness = (await server.ssrLoadModule('/tests/harness.jsx')).default
  api = (await server.ssrLoadModule('/src/services/api.js')).api
  setSession = (await server.ssrLoadModule('/src/services/session.js')).setSession
  RANGOS = (await server.ssrLoadModule('/src/features/indicadores/paneles/rangosEdad.js')).RANGOS
})
after(async () => { await server?.close() })

beforeEach(() => {
  dom = new Window({ url: 'http://localhost:5173/' })
  globalThis.window = dom; globalThis.document = dom.document; globalThis.HTMLElement = dom.HTMLElement; globalThis.Element = dom.Element
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.append(container); root = createRoot(container)
  calls = []
  respuestas = { ...DEMANDA }
  api.defaults.adapter = async (config) => {
    calls.push({ url: config.url, params: config.params })
    const nombre = config.url.replace('/indicadores/', '')
    // Los paneles de las otras áreas reciben vacíos: acá solo se prueban los de demanda.
    const datos = nombre === 'estado' ? null : nombre === 'provincias' ? ['Córdoba']
      : nombre === 'resumen' ? {} : respuestas[nombre] ?? []
    return { data: datos, status: 200, statusText: 'OK', headers: {}, config }
  }
})
afterEach(async () => { await act(async () => { root.unmount(); setSession(null) }); dom.happyDOM.abort(); dom.close() })

async function render() {
  await act(async () => { setSession(gerente); root.render(React.createElement(Harness, { initialEntries: ['/indicadores'] })) })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)) })
}
const panel = (id) => container.querySelector(`[aria-labelledby="${id}"]`)

test('los paneles de demanda van al final de la grilla', async () => {
  await render()
  const titulos = [...container.querySelectorAll('.ind-panel h2')].map((h) => h.textContent)
  assert.deepEqual(titulos.slice(-2), ['Médicos que más derivan', 'Patologías por rango de edad'])
})

test('el ranking aclara los reanálisis y las patologías su total de estudios', async () => {
  await render()
  assert.match(panel('estudios-por-medico').textContent, /Reanálisis: Médico #11: 1 reanálisis/)
  assert.doesNotMatch(panel('estudios-por-medico').textContent, /Médico #10: 0/)
  assert.match(panel('patologias-por-edad').textContent, /Fabry: 3 estudios · Pompe: 1 estudio/)
})

test('sin datos muestra el aviso en lugar del gráfico', async () => {
  respuestas = {}
  await render()
  assert.match(panel('estudios-por-medico').textContent, /No hay datos para los filtros elegidos/)
  assert.match(panel('patologias-por-edad').textContent, /No hay datos para los filtros elegidos/)
})

test('cada rango de edad tiene su campo, su nombre y un color propio', () => {
  assert.deepEqual(RANGOS.map(([campo]) => campo), ['edad_0_5', 'edad_6_11', 'edad_12_17', 'edad_18_39',
    'edad_40_59', 'edad_60_mas', 'edad_sin_informacion'])
  assert.equal(new Set(RANGOS.map(([, , color]) => color)).size, RANGOS.length)
})

test('cada panel pide su indicador una vez y sin filtros vacíos', async () => {
  await render()
  for (const ruta of ['estudios-por-medico', 'patologias-por-edad']) {
    const pedidos = calls.filter((c) => c.url === `/indicadores/${ruta}`)
    assert.equal(pedidos.length, 1)
    assert.deepEqual(pedidos[0].params, {})
  }
})
