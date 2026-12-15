import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act, StrictMode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

let server, Harness, PatologiaSelect, StudyDetail, api, setSession, restoreSession, getSession, root, container, dom, createRoot
let requests, loginRole, studyPayload, historyPayload, pathologyPayload, postedResults, geneProgress, studyDetailPayload

before(async () => {
  const bootstrap = new Window()
  globalThis.window = bootstrap
  globalThis.document = bootstrap.document
  createRoot = (await import('react-dom/client')).createRoot
  bootstrap.close()
  server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  Harness = (await server.ssrLoadModule('/tests/harness.jsx')).default
  PatologiaSelect = (await server.ssrLoadModule('/src/features/bioinformatica/components/PatologiaSelect.jsx')).default
  StudyDetail = (await server.ssrLoadModule('/src/features/estudios/SolicitudDetalle.jsx')).default
  api = (await server.ssrLoadModule('/src/services/api.js')).api
  const sessionModule = await server.ssrLoadModule('/src/services/session.js')
  setSession = sessionModule.setSession
  restoreSession = sessionModule.restoreSession
  getSession = sessionModule.getSession
})

after(async () => { await server?.close() })

beforeEach(() => {
  dom = new Window({ url: 'http://localhost:5173/' })
  globalThis.window = dom
  globalThis.document = dom.document
  globalThis.HTMLElement = dom.HTMLElement
  dom.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {
    this.dataset.scrolledIntoView = 'true'
  }
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div')
  document.body.append(container)
  root = createRoot(container)
  requests = []
  postedResults = []
  geneProgress = {}
  studyDetailPayload = null
  loginRole = 'bioinformatician'
  studyPayload = []
  historyPayload = []
  pathologyPayload = [{ codigo: 'FABRY', nombre: 'Enfermedad de Fabry' }]
  api.defaults.adapter = async (config) => {
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    requests.push({ url: config.url, method: config.method, params: config.params, body })
    let data
    if (config.url === '/auth/login') {
      data = {
        access_token: 'test-token',
        role: loginRole,
        rol: loginRole === 'super_admin' ? 'Super Admin' : 'Bioinformático',
        user_id: 7,
      }
    } else if (config.url === '/admin/users') {
      data = []
    } else if (config.url === '/bioinformatica/patologias') {
      data = pathologyPayload
    } else if (config.url === '/bioinformatica/estudios') data = studyPayload
    else if (config.url.endsWith('/iniciar') && config.method === 'patch') {
      data = { ...studyPayload[0], status: 'en_analisis', analyst_id: 7, genes: [] }
    } else if (config.url.endsWith('/variantes') && config.method === 'get') {
      data = {
        items: [{ id: 4, hgvs_c: 'c.1A>G', proteina: 'p.1', clasificacion: 'patogenica' }],
        total: 1,
        limit: 50,
        offset: 0,
      }
    }
    else if (config.url === '/bioinformatica/historial') data = historyPayload
    else if (config.url === '/solicitudes-estudio/27') data = studyDetailPayload
    else if (config.url.endsWith('/reenviar-notificacion') && config.method === 'post') {
      data = { mensaje: 'Aviso de resultado reenviado correctamente.' }
    }
    else if (config.url === '/pathologies' || config.url === '/symptoms') data = []
    else if (config.method === 'post' && config.url.endsWith('/resultados')) {
      const payload = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
      const progressKey = payload.codigo_patologia.toLowerCase()
      const pathology = studyPayload[0].pathologies?.find(
        (item) => item.code.toLowerCase() === progressKey,
      )
      const genes = pathology?.genes || studyPayload[0].genes.map((item) => (
        typeof item === 'string' ? item : item.symbol
      ))
      const state = geneProgress[progressKey] || {
        codigo_patologia: payload.codigo_patologia,
        genes_completed: [],
        variants_by_gene: {},
        observaciones: null,
      }
      state.genes_completed.push(payload.gen)
      state.variants_by_gene[payload.gen] = payload.variantes
      if (payload.observaciones) state.observaciones = payload.observaciones
      const pathologyComplete = state.genes_completed.length >= genes.length
      if (pathologyComplete) {
        const variants = genes.flatMap((symbol) => state.variants_by_gene[symbol] || [])
        postedResults = [...postedResults.filter((r) => r.codigo_patologia !== payload.codigo_patologia), {
          codigo_patologia: payload.codigo_patologia, resultado_diagnostico: 'positivo',
          variantes_detectadas: variants, hallazgos_secundarios: [], fecha_reevaluacion: null,
          observaciones: state.observaciones,
        }]
        delete geneProgress[progressKey]
      } else {
        geneProgress[progressKey] = state
      }
      const complete = postedResults.length >= (studyPayload[0].pathologies?.length || 1)
      data = {
        ...studyPayload[0], status: complete ? 'resultado_disponible' : 'en_analisis', analyst_id: 7,
        codigo_patologia: postedResults[0]?.codigo_patologia || payload.codigo_patologia,
        resultado_diagnostico: postedResults[0]?.resultado_diagnostico || null,
        variantes_detectadas: postedResults[0]?.variantes_detectadas || payload.variantes,
        hallazgos_secundarios: postedResults[0]?.hallazgos_secundarios || [], fecha_reevaluacion: null,
        results: [...postedResults],
        analysis_progress: { ...geneProgress },
      }
    }
    else throw new Error(`Petición inesperada: ${config.method} ${config.url}`)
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

async function change(input, value) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLInputElement.prototype, 'value').set.call(input, value)
    input.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })
}

test('el bioinformático llega a su bandeja al iniciar sesión y carga estudios', async () => {
  await act(async () => root.render(React.createElement(Harness, { initialEntries: ['/'] })))
  await change(document.getElementById('identifier'), 'lucas.fernandez@exoma.test')
  await change(document.getElementById('password'), 'demo')
  const loginButton = [...container.querySelectorAll('button')].find((button) => button.textContent.includes('Ingresar'))
  await act(async () => loginButton.click())
  await settle()

  assert.match(container.textContent, /Inicio \/ Dashboard/)
  assert.match(container.textContent, /Bioinformático/)
  assert.ok(requests.some((request) => request.url === '/bioinformatica/estudios'))
  assert.ok(requests.some((request) => request.url === '/bioinformatica/historial'))
  for (const section of ['inicio', 'disponibles', 'analisis', 'historial']) {
    assert.ok(container.querySelector(`a[href="/bioinformatica/dashboard?section=${section}"]`))
  }
})

test('marca con tooltip Pompe urgente en los estudios de bioinformática', async () => {
  studyPayload = [{
    id: 27,
    patient_id: 18,
    patient_name: 'Paciente Pompe',
    patient_dni: 'DOC-URGENTE',
    status: 'en_area_bioinformatica',
    analyst_id: null,
    created_at: '2026-03-01T12:00:00Z',
    genes: ['GAA'],
    pathologies: [{ code: 'POMPE', name: 'Enfermedad de Pompe', genes: ['GAA'] }],
    pompe_urgent: true,
    patient: { id: 18, clinical_revision: {}, physician: null },
    include_secondary_findings: false,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=disponibles'],
    }))
  })
  await settle()

  const urgent = container.querySelector('.bioinformatics-urgent')
  assert.ok(urgent)
  assert.match(urgent.textContent, /Pompe urgente.*Priorizar análisis/)
  assert.match(urgent.getAttribute('title'), /menor de 4 meses/)
})

test('abrir estudio muestra el análisis cuando el ID de sesión y analista difieren solo en tipo', async () => {
  studyPayload = [{
    id: 32,
    patient_id: 18,
    patient_name: 'Paciente asignado',
    patient_dni: 'DOC-32',
    status: 'en_analisis',
    analyst_id: 7,
    created_at: '2026-03-01T12:00:00Z',
    genes: ['GAA'],
    pathologies: [{ code: 'POMPE', name: 'Enfermedad de Pompe', genes: ['GAA'] }],
    patient: { id: 18, clinical_revision: {}, physician: null },
    include_secondary_findings: false,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: '7' })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=analisis'],
    }))
  })
  await settle()

  const openStudy = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Abrir estudio'))
  assert.ok(openStudy)
  assert.equal(openStudy.disabled, false)
  await act(async () => openStudy.click())

  assert.match(container.textContent, /Completar estudio #32/)
  assert.match(container.textContent, /Genes incluidos en esta patología/)
  assert.match(container.textContent, /GAA/)
  assert.equal(container.querySelector('.bioinformatics-analysis-panel').dataset.scrolledIntoView, 'true')
})

test('abrir estudio desde el dashboard expande el análisis dentro de su tarjeta', async () => {
  studyPayload = [{
    id: 33,
    patient_id: 18,
    patient_name: 'Paciente desde dashboard',
    patient_dni: 'DOC-33',
    status: 'en_analisis',
    analyst_id: 7,
    created_at: '2026-03-01T12:00:00Z',
    genes: ['GAA'],
    pathologies: [{ code: 'POMPE', name: 'Enfermedad de Pompe', genes: ['GAA'] }],
    patient: { id: 18, clinical_revision: {}, physician: null },
    include_secondary_findings: false,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=inicio'],
    }))
  })
  await settle()

  const openStudy = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Abrir estudio'))
  assert.ok(openStudy)
  await act(async () => openStudy.click())

  assert.match(container.textContent, /Inicio \/ Dashboard/)
  assert.match(container.textContent, /Completar estudio #33/)
  const analysisPanel = container.querySelector('.bioinformatics-analysis-panel')
  assert.equal(analysisPanel.dataset.scrolledIntoView, 'true')
  assert.equal(analysisPanel.closest('.bioinformatics-study-card')?.querySelector('h3')?.textContent, 'Estudio #33')
})

test('la sesión guardada se restaura al recargar la aplicación', async () => {
  const savedSession = {
    access_token: 'restored-token',
    role: 'bioinformatician',
    user_id: 7,
  }
  setSession(savedSession)
  assert.deepEqual(
    JSON.parse(window.sessionStorage.getItem('exoma-care-session')),
    savedSession,
  )
  setSession(null)
  assert.equal(window.sessionStorage.getItem('exoma-care-session'), null)

  window.sessionStorage.setItem('exoma-care-session', JSON.stringify(savedSession))

  assert.deepEqual(restoreSession(), savedSession)
  assert.deepEqual(getSession(), savedSession)
  await act(async () => root.render(React.createElement(Harness, {
    initialEntries: ['/bioinformatica/dashboard?section=inicio'],
  })))
  await settle()

  assert.match(container.textContent, /Inicio \/ Dashboard/)
  assert.ok(requests.some((request) => request.url === '/bioinformatica/estudios'))
})

test('el modo estricto no duplica las consultas iniciales del dashboard', async () => {
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(StrictMode, null, React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=inicio'],
    })))
  })
  await settle()

  assert.equal(
    requests.filter((request) => request.url === '/bioinformatica/estudios').length,
    1,
  )
  assert.equal(
    requests.filter((request) => request.url === '/bioinformatica/historial').length,
    1,
  )
})

test('el menú lateral abre el historial consultado al backend', async () => {
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=inicio'],
    }))
  })
  await settle()

  const historyLink = container.querySelector(
    'a[href="/bioinformatica/dashboard?section=historial"]',
  )
  await act(async () => historyLink.click())
  await settle()

  assert.match(container.textContent, /Historial de estudios/)
  assert.ok(requests.some((request) => request.url === '/bioinformatica/historial'))
})

test('las tarjetas muestran exclusivamente datos recibidos del estudio y del paciente', async () => {
  studyPayload = [{
    id: 27,
    patient_id: 18,
    patient_name: 'Paciente almacenado',
    patient_dni: 'DOC-ALMACENADO',
    status: 'en_area_bioinformatica',
    analyst_id: null,
    created_at: '2026-10-12T10:30:00Z',
    codigo_patologia: null,
    patient: {
      id: 18,
      dni: 'DOC-ALMACENADO',
      fecha_nacimiento: '2026-12-01',
      email: 'paciente@example.test',
      created_at: '2026-12-02T03:04:00Z',
      updated_at: '2026-12-03T03:04:00Z',
      clinical_summary: 'Resumen recuperado de la ficha.',
      clinical_revision: {},
      physician: {
        nombre: 'Médica',
        apellido: 'Solicitante',
        specialty: 'Genética médica',
        license_number: 'MN-REAL-123',
        email: 'medica@example.test',
      },
    },
    variantes_detectadas: null,
    resultado_diagnostico: null,
    hallazgos_secundarios: null,
    fecha_reevaluacion: null,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=disponibles'],
    }))
  })
  await settle()

  assert.match(container.textContent, /Paciente almacenado/)
  assert.match(container.textContent, /DOC-ALMACENADO/)
  assert.doesNotMatch(container.textContent, /Resumen clínico|Resumen recuperado de la ficha/)
  assert.match(container.textContent, /Médica Solicitante/)
  assert.match(container.textContent, /MN-REAL-123/)
  assert.doesNotMatch(container.querySelector('.bioinformatics-data-grid').textContent, /12:00/)
  assert.equal(container.textContent.includes('Mateo Benítez'), false)
  assert.equal(container.textContent.includes('BRCA1'), false)
})

test('el análisis consulta Apigen con los genes solicitados por el médico', async () => {
  studyPayload = [{
    id: 27,
    patient_id: 18,
    patient_name: 'Paciente almacenado',
    patient_dni: 'DOC-ALMACENADO',
    status: 'en_area_bioinformatica',
    analyst_id: null,
    created_at: '2026-10-12T10:30:00Z',
    genes: [{ symbol: 'GAA', origin: 'catalogo' }, { symbol: 'GBA', origin: 'manual' }],
    pathologies: [{ code: 'FABRY', name: 'Enfermedad de Fabry', genes: null }],
    include_secondary_findings: false,
    patient: { id: 18, clinical_revision: {}, physician: null },
    variantes_detectadas: null,
    resultado_diagnostico: null,
    hallazgos_secundarios: null,
    fecha_reevaluacion: null,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=disponibles'],
    }))
  })
  await settle()

  const takeStudy = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Tomar estudio'))
  await act(async () => takeStudy.click())
  await settle()

  const geneSelect = document.getElementById('bioinformatics-gene-27-FABRY')
  assert.deepEqual([...geneSelect.options].map((option) => option.value), ['', 'GAA', 'GBA'])
  assert.equal(geneSelect.value, 'GAA')
  const search = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Buscar variantes'))
  assert.equal(container.querySelector('textarea'), null)
  await act(async () => search.click())
  await settle()

  assert.ok(requests.some((request) => (
    request.method === 'get'
    && request.url === '/bioinformatica/estudios/27/variantes'
    && request.params.gen === 'GAA'
    && request.params.codigo_patologia === 'FABRY'
  )))
  assert.match(container.textContent, /GAA: c\.1A>G/)
})

test('cada patología conserva sus genes, variantes y observaciones', async () => {
  pathologyPayload = [
    { codigo: 'POMPE', nombre: 'Enfermedad de Pompe' },
    { codigo: 'FABRY', nombre: 'Enfermedad de Fabry' },
  ]
  studyPayload = [{
    id: 27,
    patient_id: 18,
    patient_name: 'Paciente almacenado',
    patient_dni: 'DOC-ALMACENADO',
    status: 'en_area_bioinformatica',
    analyst_id: null,
    created_at: '2026-10-12T10:30:00Z',
    genes: [{ symbol: 'GAA', origin: 'catalogo' }, { symbol: 'GBA', origin: 'manual' }, { symbol: 'GLA', origin: 'catalogo' }],
    pathologies: [
      { code: 'POMPE', name: 'Enfermedad de Pompe', genes: ['GAA', 'GBA'] },
      { code: 'FABRY', name: 'Enfermedad de Fabry', genes: ['GBA', 'GLA'] },
    ],
    include_secondary_findings: true,
    patient: { id: 18, clinical_revision: {}, physician: null },
    variantes_detectadas: null,
    resultado_diagnostico: null,
    hallazgos_secundarios: null,
    fecha_reevaluacion: null,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=disponibles'],
    }))
  })
  await settle()

  const takeStudy = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Tomar estudio'))
  await act(async () => takeStudy.click())
  await settle()

  const cardFor = (code) => [...container.querySelectorAll('.bioinformatics-pathology-card')]
    .find((card) => card.textContent.includes(code))
  const search = (card) => [...card.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Buscar variantes'))
  const checkboxFor = (card, text) => [...card.querySelectorAll('input[type="checkbox"]')]
    .find((input) => input.closest('label')?.textContent.includes(text))
  const pompe = cardFor('POMPE')
  const fabry = cardFor('FABRY')
  assert.ok(pompe && fabry)
  assert.deepEqual([...pompe.querySelector('select').options].map((option) => option.value), ['', 'GAA', 'GBA'])
  assert.deepEqual([...fabry.querySelector('select').options].map((option) => option.value), ['', 'GBA', 'GLA'])
  assert.match(pompe.querySelector('.bioinformatics-requested-genes').textContent, /GAA.*GBA/)
  assert.match(fabry.querySelector('.bioinformatics-requested-genes').textContent, /GBA.*GLA/)
  assert.equal(pompe.querySelector('select option[value="GBA"]').disabled, true)
  assert.ok(pompe.querySelector('textarea'))
  assert.ok(fabry.querySelector('textarea'))

  await act(async () => search(pompe).click())
  await settle()
  await act(async () => checkboxFor(pompe, 'GAA: c.1A>G').click())
  assert.match(container.textContent, /Seleccionadas: 1/)
  const pompeObservations = pompe.querySelector('textarea')
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLTextAreaElement.prototype, 'value').set.call(pompeObservations, 'Observación para Pompe')
    pompeObservations.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })

  const submitResult = async (card) => {
    const save = [...card.querySelectorAll('button')].find((button) =>
      button.textContent.includes('Guardar') || button.textContent.includes('Completar resultado'))
    assert.equal(save.disabled, false)
    await act(async () => save.closest('form').dispatchEvent(new dom.Event('submit', { bubbles: true, cancelable: true })))
    await settle()
  }
  const postedResultsRequests = () => requests.filter(
    (r) => r.method === 'post' && r.url === '/bioinformatica/estudios/27/resultados')

  await submitResult(pompe)
  assert.match(container.textContent, /Gen GAA guardado para POMPE\. Ahora analizá GBA/)
  assert.equal(postedResultsRequests().length, 1)
  assert.equal(postedResultsRequests()[0].body.codigo_patologia, 'POMPE')
  assert.equal(postedResultsRequests()[0].body.gen, 'GAA')
  assert.deepEqual(postedResultsRequests()[0].body.variantes.map((variant) => variant.gen), ['GAA'])
  assert.equal(postedResultsRequests()[0].body.observaciones, 'Observación para Pompe')
  assert.match(cardFor('POMPE').textContent, /Progreso de genes: 1 de 2/)
  assert.match(cardFor('POMPE').textContent, /GAA: c\.1A>G/)
  assert.equal(cardFor('POMPE').querySelector('select').value, 'GBA')
  assert.equal(cardFor('POMPE').querySelector('select option[value="GAA"]').disabled, true)
  assert.equal(cardFor('FABRY').querySelector('textarea').value, '')

  await act(async () => search(pompe).click())
  await settle()
  await act(async () => checkboxFor(pompe, 'GBA: c.1A>G').click())
  await submitResult(pompe)
  assert.match(container.textContent, /Patología POMPE completada\. Falta analizar: FABRY/)
  assert.equal(postedResultsRequests()[1].body.gen, 'GBA')
  assert.deepEqual(postedResultsRequests()[1].body.variantes.map((variant) => variant.gen), ['GBA'])
  assert.match(cardFor('POMPE').textContent, /Diagnóstico:/)

  await act(async () => search(fabry).click())
  await settle()
  await act(async () => checkboxFor(fabry, 'GBA: c.1A>G').click())
  const fabryObservations = fabry.querySelector('textarea')
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.HTMLTextAreaElement.prototype, 'value').set.call(fabryObservations, 'Observación para Fabry')
    fabryObservations.dispatchEvent(new dom.Event('input', { bubbles: true }))
  })
  await submitResult(fabry)
  assert.equal(postedResultsRequests().length, 3)
  assert.equal(postedResultsRequests()[2].body.codigo_patologia, 'FABRY')
  assert.equal(postedResultsRequests()[2].body.gen, 'GBA')
  assert.equal(postedResultsRequests()[2].body.observaciones, 'Observación para Fabry')
  await act(async () => search(fabry).click())
  await settle()
  await act(async () => checkboxFor(fabry, 'GLA: c.1A>G').click())
  await submitResult(fabry)
  assert.equal(postedResultsRequests().length, 4)
  assert.equal(postedResultsRequests()[3].body.gen, 'GLA')
  assert.match(container.textContent, /Historial de estudios/)
})

test('el detalle presenta el resultado completo y separado para cada patología', async () => {
  studyDetailPayload = {
    id: 27,
    status: 'resultado_disponible',
    patient_name: 'Paciente almacenado',
    created_at: '2026-10-12T10:30:00Z',
    pathologies: [{ code: 'FABRY', name: 'Enfermedad de Fabry' }, { code: 'MPS1', name: 'Mucopolisacaridosis tipo 1' }],
    genes: [{ symbol: 'GLA', origin: 'catalogo' }, { symbol: 'IDUA', origin: 'catalogo' }],
    reanalyses: [],
    operations: [],
    include_secondary_findings: true,
    is_reanalysis: false,
    result: {
      codigo_patologia: 'FABRY',
      resultado_diagnostico: 'negativo',
      variantes_detectadas: [{ gen: 'GLA', hgvs_c: 'c.-10C>A', clasificacion: 'vus' }],
      hallazgos_secundarios: [],
      observaciones: 'Nota clínica de Fabry',
      fecha_reevaluacion: '2027-12-14',
      results: [
        {
          codigo_patologia: 'FABRY',
          resultado_diagnostico: 'negativo',
          variantes_detectadas: [{ gen: 'GLA', hgvs_c: 'c.-10C>A', clasificacion: 'vus' }],
          hallazgos_secundarios: [],
          observaciones: 'Nota clínica de Fabry',
          fecha_reevaluacion: '2027-12-14',
        },
        {
          codigo_patologia: 'MPS1',
          resultado_diagnostico: 'portador',
          variantes_detectadas: [{ gen: 'IDUA', hgvs_c: 'c.-14_10del', clasificacion: 'patogenica' }],
          hallazgos_secundarios: [],
          observaciones: null,
          fecha_reevaluacion: null,
        },
      ],
    },
  }
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'treating_physician', user_id: 7 })
    root.render(React.createElement(MemoryRouter, { initialEntries: ['/estudios/27'] },
      React.createElement(Routes, null,
        React.createElement(Route, { path: '/estudios/:studyId', element: React.createElement(StudyDetail, {
          session: { role: 'treating_physician', access_token: 'test-token', user_id: 7 },
        }) }),
      ),
    ))
  })
  await settle()

  const pathologyResults = [...container.querySelectorAll('.est-pathology-result')]
  assert.equal(pathologyResults.length, 2)
  assert.match(pathologyResults[0].textContent, /FABRY.*Diagnóstico.*negativo.*GLA: c\.-10C>A.*Observaciones.*Nota clínica de Fabry/)
  assert.match(pathologyResults[1].textContent, /MPS1.*Diagnóstico.*portador.*IDUA: c\.-14_10del/)
  assert.equal(pathologyResults[1].textContent.includes('Nota clínica de Fabry'), false)
})

test('el historial permite reenviar el aviso del resultado al paciente y al médico', async () => {
  historyPayload = [{
    id: 31,
    patient_id: 18,
    patient_name: 'Paciente persistido',
    patient_dni: 'DOC-31',
    status: 'resultado_disponible',
    analyst_id: 7,
    created_at: '2026-10-12T10:30:00Z',
    codigo_patologia: 'PERSISTED-CODE',
    patient: { id: 18, email: 'paciente@example.test' },
    variantes_detectadas: [],
    resultado_diagnostico: 'negativo',
    hallazgos_secundarios: [],
    fecha_reevaluacion: null,
  }]
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'bioinformatician', user_id: 7 })
    root.render(React.createElement(Harness, {
      initialEntries: ['/bioinformatica/dashboard?section=historial'],
    }))
  })
  await settle()

  const resendButton = [...container.querySelectorAll('button')]
    .find((button) => button.textContent.includes('Reenviar aviso'))
  assert.ok(resendButton)
  await act(async () => resendButton.click())
  await settle()

  assert.ok(requests.some((request) => (
    request.method === 'post'
    && request.url === '/bioinformatica/estudios/31/reenviar-notificacion'
  )))
  assert.match(container.textContent, /Se reenvió el aviso de resultado disponible/)
})

test('un superadministrador no puede abrir la bandeja bioinformática', async () => {
  await act(async () => {
    setSession({ access_token: 'test-token', role: 'super_admin', rol: 'Super administrador' })
    root.render(React.createElement(Harness, { initialEntries: ['/bioinformatica/dashboard'] }))
  })
  await settle()

  assert.match(container.textContent, /Administración de usuarios/)
  assert.equal(container.textContent.includes('Bandeja de análisis'), false)
  assert.equal(requests.some((request) => request.url === '/bioinformatica/estudios'), false)
})

test('el Super Admin llega al dashboard de usuarios al iniciar sesión', async () => {
  loginRole = 'super_admin'
  await act(async () => root.render(React.createElement(Harness, { initialEntries: ['/'] })))
  await change(document.getElementById('identifier'), 'superadmin@example.test')
  await change(document.getElementById('password'), 'demo')
  const loginButton = [...container.querySelectorAll('button')].find((button) => button.textContent.includes('Ingresar'))
  await act(async () => loginButton.click())
  await settle()

  assert.match(container.textContent, /Administración de usuarios/)
  assert.ok(requests.some((request) => request.url === '/admin/users'))
})

test('el selector carga el catálogo CDSS y mantiene código como valor controlado', async () => {
  await act(async () => root.render(React.createElement(PatologiaSelect, {
    value: 'FABRY',
    onChange: () => {},
  })))
  await settle()

  const input = container.querySelector('#bioinformatics-pathology')
  assert.equal(input.type, 'text')
  assert.equal(input.value, 'Enfermedad de Fabry (FABRY)')
  assert.equal(container.querySelectorAll('input').length, 1)
  assert.equal(container.querySelector('select'), null)
  assert.ok(requests.some((request) => request.url === '/bioinformatica/patologias'))
})

test('el selector pagina el catálogo y lo carga una sola vez en StrictMode', async () => {
  pathologyPayload = Array.from({ length: 53 }, (_, index) => ({
    codigo: `P${String(index + 1).padStart(3, '0')}`,
    nombre: `Patología ${index + 1}`,
  }))

  await act(async () => root.render(React.createElement(StrictMode, null, React.createElement(PatologiaSelect, {
    value: '',
    onChange: () => {},
  }))))
  await settle()

  const input = container.querySelector('#bioinformatics-pathology')
  await act(async () => input.focus())
  assert.equal(container.querySelectorAll('input').length, 1)
  assert.equal(container.querySelectorAll('[role="option"]').length, 25)
  assert.match(container.textContent, /Mostrando 1-25 de 53/)
  assert.equal(
    requests.filter((request) => request.url === '/bioinformatica/patologias').length,
    1,
  )

  const nextPage = [...container.querySelectorAll('button')]
    .find((button) => button.textContent === 'Siguiente')
  await act(async () => nextPage.click())
  assert.equal(container.querySelectorAll('[role="option"]').length, 25)
  assert.match(container.textContent, /Patología 26 \(P026\)/)
  assert.match(container.textContent, /Mostrando 26-50 de 53/)

  let selectedCode = null
  await act(async () => root.render(React.createElement(PatologiaSelect, {
    value: '',
    onChange: (event) => { selectedCode = event.target.value },
  })))
  await settle()
  await act(async () => container.querySelector('#bioinformatics-pathology').focus())
  await change(container.querySelector('#bioinformatics-pathology'), 'P053')
  assert.equal(container.querySelectorAll('[role="option"]').length, 1)
  assert.match(container.textContent, /Patología 53 \(P053\)/)
  assert.match(container.textContent, /Mostrando 1-1 de 1/)
  const result = [...container.querySelectorAll('[role="option"] button')]
    .find((button) => button.textContent.includes('P053'))
  await act(async () => result.click())
  assert.equal(selectedCode, 'P053')
  assert.equal(container.querySelector('[role="listbox"]'), null)
  assert.equal(container.textContent.includes('No se encontraron patologías.'), false)
  assert.equal(
    container.querySelector('#bioinformatics-pathology').value,
    'Patología 53 (P053)',
  )
})
