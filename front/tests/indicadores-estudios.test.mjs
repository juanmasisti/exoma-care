// Paneles de estudios y pagos (Tomás) en Indicadores: títulos, notas, tarjetas y filtros que viajan al back.
import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'

let server, api, createRoot, Harness, setSession, root, container, dom, calls

const gerente = { access_token: 'test-token', role: 'medical_manager', rol: 'Gerente' }
const RESPUESTAS = {
  estado: { status: 'ok', finished_at: '2026-12-14T03:00:00', detail: '{}' },
  provincias: ['Buenos Aires', 'Córdoba'],
  resumen: { muestras: 3, tasa_remuestreo: 33.3, estudios: 129, dias_punta_a_punta: 39.8, ingresos_usd_cents: 4792750, ingresos_ars_cents: 0 },
  'remuestreo-por-centro': [],
  'estudios-por-mes': [{ mes: '2026-11', etiqueta: 'nov 2026', estudios: 4 }],
  'estudios-por-patologia': [{ codigo: 'FABRY', nombre: 'Enfermedad de Fabry', estudios: 4 }],
  'embudo-estudios': [{ etapa: 1, nombre: 'Solicitados', estudios: 5, porcentaje: 100 }, { etapa: 2, nombre: 'Con presupuesto', estudios: 4, porcentaje: 80 }],
  'duracion-por-mes': [{ mes: '2026-10', etiqueta: 'oct 2026', dias_promedio: 20, estudios: 1 }],
  'ingresos-por-mes': [{ mes: '2026-10', etiqueta: 'oct 2026', pagos: 2, paciente_usd_cents: 60080, obra_social_usd_cents: 44800, usd_cents: 104880, ars_cents: 60080000 }],
  'obras-sociales': [{ nombre: 'OSDE', pagos: 2, usd_cents: 104880, porcentaje: 50 }],
  'cobertura-por-obra-social': [{ nombre: 'OSDE', pagos: 2, cobertura_promedio: 90, paciente_promedio_usd_cents: 5040, obra_social_promedio_usd_cents: 47400 }],
  coberturas: [{ nombre: 'Swiss Medical', solicitadas: 1, autorizadas: 0, rechazadas: 1, pendientes: 0, porcentaje_rechazo: 100, horas_promedio: 24 }],
  'medios-de-pago': [{ codigo: 'efectivo', nombre: 'Efectivo', pagos: 2, usd_cents: 85000, porcentaje: 50 }],
  cuotas: [{ cuotas: 6, etiqueta: '6 cuotas', pagos: 1, porcentaje: 100 }],
  'cupones-por-medico': [{ etiqueta: 'Médico #11', especialidad: 'Pediatría', cupones: 1, descuento_usd_cents: 1120 }],
  'ingresos-por-patologia': [{ codigo: 'POMPE', nombre: 'Enfermedad de Pompe', pagos: 1, usd_cents: 54880, ticket_promedio_usd_cents: 54880 }],
  'reanalisis-por-patologia': [],
  // Paneles de Camila: también están en la página.
  'resultados-por-patologia': [], 'tiempos-bioinformaticos': [], 'pompe-urgente': [],
  'tiempos-logisticos': [],
  // Demanda clínica (Juanma): sus paneles van al final de la grilla.
  'estudios-por-medico': [],
  'patologias-por-edad': [],
}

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
  api.defaults.adapter = async (config) => {
    calls.push({ url: config.url, params: config.params })
    const nombre = config.url.replace('/indicadores/', '')
    if (!(nombre in RESPUESTAS)) throw new Error(`Petición inesperada ${config.url}`)
    return { data: RESPUESTAS[nombre], status: 200, statusText: 'OK', headers: {}, config }
  }
})
afterEach(async () => { await act(async () => { root.unmount(); setSession(null) }); dom.happyDOM.abort(); dom.close() })

async function render() {
  await act(async () => { setSession(gerente); root.render(React.createElement(Harness, { initialEntries: ['/indicadores'] })) })
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)) })
}
const titulos = () => [...container.querySelectorAll('.ind-panel h2')].map((h) => h.textContent)
const panel = (id) => container.querySelector(`[aria-labelledby="${id}"]`)

test('muestra un panel por pregunta de estudios y pagos, entre el de remuestreo y los de bioinformática', async () => {
  await render()
  assert.deepEqual(titulos(), ['Remuestreo por centro', 'Estudios solicitados por mes', 'Estudios por patología',
    'Embudo de estudios', 'Duración de punta a punta', 'Reanálisis por patología', 'Ingresos por mes (dólares)',
    'Cobrado en pesos por mes', 'Obras sociales más usadas', 'Cobertura promedio por obra social',
    'Coberturas autorizadas y rechazadas', 'Medios de pago', 'Pagos en cuotas', 'Descuentos con cupones por médico',
    'Ingresos por patología', 'Resultados por patología', 'Tiempos en logística', 'Tiempos en bioinformática', 'Pompe urgente contra el resto',
    'Médicos que más derivan', 'Patologías por rango de edad'])
})

test('las tarjetas suman estudios, ingresos en dólares y días de punta a punta', async () => {
  await render()
  const tarjetas = [...container.querySelectorAll('.ind-tarjeta')].map((t) => t.textContent)
  assert.ok(tarjetas.includes('Estudios solicitados129'))
  assert.ok(tarjetas.includes('Ingresos del períodoUS$ 47.928'))
  assert.ok(tarjetas.includes('Punta a punta (promedio)39,8 días'))
})

test('los montos llegan en centavos y se muestran en dólares; las notas dicen lo que no entra en el gráfico', async () => {
  await render()
  assert.match(panel('obras-sociales').textContent, /OSDE: US\$ 1\.049/)
  assert.match(panel('cobertura-por-obra-social').textContent, /el paciente paga US\$ 50 en promedio/)
  assert.match(panel('coberturas').textContent, /Swiss Medical: 100% rechazadas, responde en 24 h en promedio/)
  assert.match(panel('cupones-por-medico').textContent, /Médico #11: 1 cupón/)
  assert.match(panel('ingresos-por-patologia').textContent, /ticket US\$ 549/)
  assert.match(panel('reanalisis-por-patologia').textContent, /No hay datos para los filtros elegidos/)
})

test('cada panel pide su indicador con los filtros vacíos fuera del pedido', async () => {
  await render()
  const pedidos = calls.filter((c) => c.url === '/indicadores/embudo-estudios')
  assert.equal(pedidos.length, 1)
  assert.deepEqual(pedidos[0].params, {})
})
