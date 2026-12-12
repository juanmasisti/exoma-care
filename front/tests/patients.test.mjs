import assert from 'node:assert/strict'
import { after, afterEach, before, beforeEach, test } from 'node:test'
import { Window } from 'happy-dom'
import { createServer } from 'vite'
import React, { act } from 'react'
import { AxiosError } from 'axios'

let server, Harness, api, setSession, createRoot, root, container, dom
let calls, records, rejectSave, conflict
const doctor = { access_token: 'test-token', role: 'treating_physician', rol: 'Médico' }
const terms = [1,2,3,4].map((id) => ({ id, code: String(id), label: `Síntoma demo ${id}`, code_system: 'SNOMED' }))
const catalog = [{ id:1,name:'Enfermedad de Fabry',apigen_code:'fabry',cardinal_symptom:terms[0],secondary_symptoms:[terms[1],terms[2]] },
  { id:2,name:'Enfermedad de Pompe',cardinal_symptom:terms[3],secondary_symptoms:[] },
  { id:3,name:'Enfermedad desvinculada',apigen_code:'no-existe',cardinal_symptom:terms[3],secondary_symptoms:[] }]
const studyCatalog = [{ code:'FABRY',name:'Enfermedad de Fabry',genes:['GLA'] },{ code:'POMPE',name:'Enfermedad de Pompe',genes:['GAA'] }]
const patient = () => ({ id:1,dni:'45000111',first_name:'Ana',last_name:'Prueba',birth_date:'1990-01-01',phone:'000',email:'ana@example.test',clinical_summary:'Resumen ficticio original',suspicion_type:'clinical',family_history:'',pathology_ids:[1],symptom_ids:[1],symptoms:[terms[0]],suspicions:[{pathology_id:1,name:'Enfermedad de Fabry',valid:true,criterion:'cardinal',definition:catalog[0]}],version:1,access_status:'pending',created_by_physician_id:1,clinical_record_complete:true })

before(async () => {
  const bootstrap = new Window()
  globalThis.window=bootstrap; globalThis.document=bootstrap.document
  createRoot=(await import('react-dom/client')).createRoot
  bootstrap.close()
  server=await createServer({server:{middlewareMode:true,hmr:false},appType:'custom'})
  Harness=(await server.ssrLoadModule('/tests/harness.jsx')).default
  api=(await server.ssrLoadModule('/src/services/api.js')).api
  setSession=(await server.ssrLoadModule('/src/services/session.js')).setSession
})
after(async () => { await server?.close() })

beforeEach(() => {
  dom=new Window({url:'http://localhost:5173/'})
  globalThis.window=dom;globalThis.document=dom.document;globalThis.HTMLElement=dom.HTMLElement
  globalThis.IS_REACT_ACT_ENVIRONMENT=true
  container=document.createElement('div');document.body.append(container);root=createRoot(container)
  calls=[];records=[];rejectSave=false;conflict=false
  api.defaults.adapter=async (config) => {
    const body=typeof config.data==='string'?JSON.parse(config.data):config.data
    calls.push({url:config.url,method:config.method,body,params:config.params})
    let data
    if(config.url==='/auth/login') data=doctor
    else if(config.url==='/pathologies') data=catalog
    else if(config.url==='/solicitudes-estudio/catalogo') data=studyCatalog
    else if(config.url==='/solicitudes-estudio/genes') data=['EXTRA1']
    else if(config.url==='/terminology/symptoms') data=terms.map(t=>({...t,selection_token:String(t.id)}))
    else if(config.url==='/terminology/symptoms/import') data=terms.find(t=>String(t.id)===body.selection_token)
    else if(config.url.endsWith('/history')) data=[{version:1,changed_by_name:'Médico Demo',changed_at:'2026-10-29T12:00:00',snapshot:{patient_data:{clinical_summary:'Resumen ficticio original'},suspicions:patient().suspicions}}]
    else if(config.url==='/patients' && config.method==='get') {
      const q=config.params.q.toLowerCase()
      const visible=records.filter((r)=>`${r.first_name} ${r.last_name} ${r.dni}`.toLowerCase().includes(q))
      data={items:visible.map((r)=>({...r,pathology_names:r.suspicions.map((s)=>s.name)})),total:visible.length,offset:0,limit:20}
    } else if(config.url==='/patients/validate') data={valid:true,results:patient().suspicions}
    else if(config.url.startsWith('/patients/') && config.method==='get') data=records.find((r)=>r.id===Number(config.url.split('/')[2]))??patient()
    else if(config.url.startsWith('/patients') && ['post','put'].includes(config.method)) {
      if(rejectSave) throw new AxiosError('validation','ERR_BAD_REQUEST',config,null,{status:422,data:{detail:{message:'Todas las sospechas clínicas deben cumplir los criterios.',results:[patient().suspicions[0],{pathology_id:2,name:'Enfermedad de Pompe',valid:false,criterion:'insufficient_symptoms'}]}}})
      if(conflict) throw new AxiosError('version','ERR_BAD_REQUEST',config,null,{status:409,data:{detail:'Otra edición modificó el paciente. Recargá su ficha antes de guardar.'}})
      const results=body.pathology_ids.map((id)=>({pathology_id:id,name:catalog.find((p)=>p.id===id).name,valid:true,criterion:body.suspicion_type==='family'?'family_history':'cardinal'}))
      data={...patient(),...body,initial_study_id:body.initial_study?9:null,id:1,version:config.method==='put'?2:1,symptoms:terms.filter((t)=>body.symptom_ids.includes(t.id)),suspicions:results}
      records=[data]
    } else throw new Error(`Petición inesperada ${config.method} ${config.url}`)
    return {data,status:200,statusText:'OK',headers:{},config}
  }
})
afterEach(async () => { await act(async()=>{root.unmount();setSession(null)});dom.happyDOM.abort();dom.close() })

async function render(path,session=doctor) {
  await act(async()=>{setSession(session);root.render(React.createElement(Harness,{initialEntries:[path]}))})
  await settle()
}
async function settle() { await act(async()=>{await new Promise((resolve)=>setTimeout(resolve,320))}) }
function control(label) {
  const item=[...container.querySelectorAll('label')].find((l)=>l.textContent.trim().replace(/ \*$/,'')===label)
  assert.ok(item,`No se encontró ${label}`)
  return item.htmlFor?document.getElementById(item.htmlFor):item.querySelector('input')
}
function button(label) {
  const item=[...container.querySelectorAll('button')].find((b)=>b.textContent.trim()===label)
  assert.ok(item,`No se encontró botón ${label}`);return item
}
async function click(item) { await act(async()=>item.click()) }
async function change(item,value) {
  if(item.tagName==='SELECT' && item.closest('.term-picker')) {
    await change(item.closest('.term-picker').querySelector('input'),'sintoma')
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,310))})
  }
  await act(async()=>{
    const proto=item.tagName==='SELECT'?dom.HTMLSelectElement.prototype:item.tagName==='TEXTAREA'?dom.HTMLTextAreaElement.prototype:dom.HTMLInputElement.prototype
    Object.getOwnPropertyDescriptor(proto,'value').set.call(item,value)
    item.dispatchEvent(new dom.Event(item.tagName==='SELECT'?'change':'input',{bubbles:true}))
  })
}
async function fillPersonal() {
  for(const [label,value] of [['DNI','45000111'],['Nombre','Ana'],['Apellido','Prueba'],['Fecha de nacimiento','1990-01-01'],['Teléfono','000'],['Email de contacto','ana@example.test'],['Resumen de historia clínica','Resumen ficticio']]) await change(control(label),value)
}

test('el login del médico abre pacientes y conserva la navegación al catálogo',async()=>{
  await render('/',null)
  await change(document.getElementById('identifier'),'medico@example.test')
  await change(document.getElementById('password'),'demo-test')
  await click(button('Ingresar al portal'));await settle()
  assert.equal(container.querySelector('h1').textContent,'Pacientes')
  assert.ok(container.querySelector('a[href="/catalogo/patologias"]'))
  assert.ok(calls.some((c)=>c.url==='/patients'))
})

test('el listado consulta el backend y busca por nombre',async()=>{
  records=[patient()]
  await render('/medico/pacientes')
  assert.match(container.textContent,/Prueba, Ana/)
  await change(control('Buscar pacientes'),'Ausente');await settle()
  assert.match(container.textContent,/No se encontraron pacientes/)
  assert.equal(calls.filter((c)=>c.url==='/patients').at(-1).params.q,'Ausente')
})

test('el alta clínica sin solicitud inicial guarda paciente y no crea estudios ni credenciales',async()=>{
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Crear la solicitud inicial'))
  await click(control('Enfermedad de Fabry'))
  await change(control('Seleccionar síntomas presentes'),'1')
  await click(button('Guardar paciente'));await settle()
  const request=calls.find((c)=>c.url==='/patients'&&c.method==='post')
  assert.deepEqual(request.body.pathology_ids,[1])
  assert.deepEqual(request.body.symptom_ids,[1])
  assert.equal(request.body.suspicion_type,'clinical')
  assert.match(container.textContent,/Paciente registrado/)
  assert.match(container.textContent,/Pendiente de habilitación/)
  assert.equal(request.body.initial_study,undefined)
  assert.equal(calls.some((c)=>c.method!=='get'&&/studies|users|solicitudes-estudio/.test(c.url)),false)
})

test('la sospecha familiar permite guardar sin síntomas con antecedente',async()=>{
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await change(control('Tipo de sospecha'),'family')
  await change(control('Antecedente familiar documentado'),'Antecedente ficticio documentado')
  await click(control('Enfermedad de Fabry'))
  await click(control('Crear la solicitud inicial'))
  await click(button('Guardar paciente'));await settle()
  const request=calls.find((c)=>c.url==='/patients'&&c.method==='post')
  assert.equal(request.body.suspicion_type,'family')
  assert.deepEqual(request.body.symptom_ids,[])
  assert.equal(request.body.family_history,'Antecedente ficticio documentado')
  assert.match(container.textContent,/Sospecha familiar/)
})

test('un rechazo mixto muestra el criterio por patología y conserva el formulario',async()=>{
  rejectSave=true
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Enfermedad de Fabry'));await click(control('Enfermedad de Pompe'))
  await change(control('Seleccionar síntomas presentes'),'1')
  await click(button('Guardar paciente'))
  assert.match(container.querySelector('[role="alert"]').textContent,/Todas las sospechas/)
  assert.match(container.querySelector('[aria-label="Resultados por sospecha"]').textContent,/Enfermedad de Pompe/)
  assert.equal(control('Nombre').value,'Ana')
  assert.equal(records.length,0)
})

test('la edición envía versión y un conflicto conserva el texto nuevo',async()=>{
  records=[patient()];conflict=true
  await render('/medico/pacientes/1/editar')
  await change(control('Resumen de historia clínica'),'Resumen nuevo sin sobrescribir')
  await click(button('Guardar cambios'))
  const request=calls.find((c)=>c.method==='put')
  assert.equal(request.body.version,1)
  assert.match(container.querySelector('[role="alert"]').textContent,/Otra edición/)
  assert.equal(control('Resumen de historia clínica').value,'Resumen nuevo sin sobrescribir')
})

test('la ficha presenta el historial guardado sin reinterpretar la evidencia',async()=>{
  records=[patient()]
  await render('/medico/pacientes/1')
  await click(button('Historial de cambios (1)'))
  assert.match(container.querySelector('[role="tabpanel"]').textContent,/Resumen ficticio original/)
  assert.match(container.querySelector('[role="tabpanel"]').textContent,/Médico Demo/)
})

test('el gerente no puede entrar a pacientes ni dispara peticiones de pacientes',async()=>{
  await render('/medico/pacientes',{...doctor,role:'medical_manager',rol:'Gerente'})
  assert.equal(container.querySelector('h1').textContent,'Catálogo de patologías')
  assert.equal(calls.some((c)=>c.url.startsWith('/patients')),false)
})

test('dictado en edición bloquea guardar hasta revisar y envía solo texto aceptado con versión',async()=>{
  let recognition
  dom.SpeechRecognition=class { constructor(){recognition=this} start(){} abort(){} stop(){} }
  await render('/medico/pacientes/1/editar')
  await click(button('Iniciar dictado'))
  await act(async()=>{recognition.onstart();recognition.onresult({results:[Object.assign([{transcript:'Frase dictada ficticia.'}],{isFinal:true})]})})
  assert.equal(button('Guardar cambios').disabled,true)
  await act(async()=>recognition.onend())
  assert.equal(button('Guardar cambios').disabled,true)
  assert.equal(calls.some(c=>c.method==='put'),false)
  assert.equal(control('Resumen de historia clínica').value,'Resumen ficticio original')
  await click(button('Añadir al resumen'))
  assert.equal(control('Resumen de historia clínica').value,'Resumen ficticio original\n\nFrase dictada ficticia.')
  await click(button('Guardar cambios'));await settle()
  const request=calls.find(c=>c.method==='put')
  assert.equal(request.body.version,1)
  assert.equal(request.body.clinical_summary,'Resumen ficticio original\n\nFrase dictada ficticia.')
  assert.equal(Object.keys(request.body).some(k=>/audio|transcript|dictation/.test(k)),false)
})

test('dictado descartado en alta permite guardar el resumen escrito sin texto de voz',async()=>{
  let recognition
  dom.webkitSpeechRecognition=class { constructor(){recognition=this} start(){} abort(){} stop(){} }
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Enfermedad de Fabry'));await change(control('Seleccionar síntomas presentes'),'1')
  await click(button('Iniciar dictado'))
  await act(async()=>recognition.onresult({results:[Object.assign([{transcript:'Descartar esta frase'}],{isFinal:true})]}))
  assert.equal(button('Guardar paciente').disabled,true)
  await click(button('Descartar dictado'));await click(button('Guardar paciente'));await settle()
  assert.equal(calls.find(c=>c.url==='/patients'&&c.method==='post').body.clinical_summary,'Resumen ficticio')
})

test('cambiar de paciente desmonta captura y no permite guardar datos de la ficha anterior mientras carga',async()=>{
  let recognition, releasePatient
  const previousAdapter=api.defaults.adapter
  api.defaults.adapter=async config=>{
    if(config.url==='/patients/2'&&config.method==='get') return new Promise(resolve=>{
      releasePatient=()=>resolve({data:{...patient(),id:2,first_name:'Otro',clinical_summary:'Resumen segundo paciente',version:3},status:200,statusText:'OK',headers:{},config})
    })
    return previousAdapter(config)
  }
  dom.SpeechRecognition=class { constructor(){recognition=this} start(){} abort(){this.aborted=true} stop(){} }
  await render('/medico/pacientes/1/editar');await click(button('Iniciar dictado'))
  const oldResult=recognition.onresult
  await act(async()=>root.render(React.createElement(Harness,{initialEntries:['/medico/pacientes/1/editar'],navigateTo:'/medico/pacientes/2/editar'})))
  assert.equal(recognition.aborted,true)
  assert.equal(Boolean(document.getElementById('patient-summary')),false,'No mostrar ni permitir guardar la ficha anterior mientras carga la siguiente')
  await act(async()=>oldResult({results:[Object.assign([{transcript:'Texto del primer paciente'}],{isFinal:true})]}))
  await act(async()=>releasePatient());await settle()
  assert.equal(control('Nombre').value,'Otro');assert.equal(control('Resumen de historia clínica').value,'Resumen segundo paciente')
  assert.equal(button('Guardar cambios').disabled,false)
  await click(button('Guardar cambios'));await settle()
  const saved=calls.find(c=>c.method==='put');assert.equal(saved.url,'/patients/2');assert.equal(saved.body.version,3)
  assert.equal(saved.body.clinical_summary,'Resumen segundo paciente')
})

for (const path of ['/medico/pacientes', '/medico/pacientes/nuevo', '/medico/pacientes/1', '/catalogo/patologias']) {
  test(`superadministrador no consulta APIs clínicas desde ${path}`, async () => {
    await render(path, { access_token: 'test', role: 'super_admin' })
    assert.ok(!calls.some(c => c.url.startsWith('/patients') || c.url === '/pathologies'))
    assert.ok(!container.querySelector('a[href="/medico/pacientes"]'))
    assert.ok(!container.querySelector('a[href="/catalogo/patologias"]'))
  })
}
test('ficha con conceptos SNOMED no muestra aviso DEMO', async () => {
  await render('/medico/pacientes/1')
  assert.doesNotMatch(container.textContent, /síntomas de demostración históricos/)
})


function apigenOption(name) {
  const label=[...container.querySelectorAll('label.est-option')].find((l)=>l.textContent.includes(name))
  assert.ok(label,`No se encontró la opción de Apigen ${name}`);return label.querySelector('input')
}
function initialGenes() { return [...container.querySelectorAll('[aria-label="Genes seleccionados"] li')].map((li)=>li.textContent.trim()) }
function location() { return document.querySelector('[data-testid="location"]').textContent }

test('el alta toma las patologías de la solicitud inicial de las sospechas, sin repetir la lista',async()=>{
  await render('/medico/pacientes/nuevo')
  assert.match(container.textContent,/Solicitud de estudio inicial/)
  assert.equal(control('Crear la solicitud inicial').checked,true)
  await click(control('Enfermedad de Fabry'));await settle()
  const apigenPathologies=[...container.querySelectorAll('label.est-option')].filter((l)=>/Enfermedad de/.test(l.textContent))
  assert.equal(apigenPathologies.length,0)
  assert.match(container.textContent,/Patologías de la solicitud: Enfermedad de Fabry/)
  assert.deepEqual(initialGenes(),['GLA'])
  await click(control('Enfermedad de Fabry'))
  assert.deepEqual(initialGenes(),[])
})

test('una sospecha sin patología de Apigen avisa y no suma genes',async()=>{
  await render('/medico/pacientes/nuevo')
  await click(control('Enfermedad de Pompe'));await settle()
  assert.match(container.textContent,/Enfermedad de Pompe no tiene una patología de Apigen vinculada/)
  assert.deepEqual(initialGenes(),[])
})

test('guardar con solicitud inicial la envía junto al paciente y abre el estudio',async()=>{
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Enfermedad de Fabry'));await change(control('Seleccionar síntomas presentes'),'1')
  await change(document.getElementById('initial-gene-input'),'extra1');await click(button('Agregar'))
  await click(apigenOption('Incluir búsqueda de hallazgos secundarios'))
  await click(button('Guardar paciente'));await settle()
  const request=calls.find((c)=>c.url==='/patients'&&c.method==='post')
  assert.deepEqual(request.body.initial_study,{pathology_codes:['FABRY'],additional_genes:['EXTRA1'],include_secondary_findings:true})
  assert.equal(location(),'/estudios/9')
})

test('sin la casilla no pide el catálogo de Apigen y abre la ficha',async()=>{
  await render('/medico/pacientes/nuevo')
  await click(control('Crear la solicitud inicial'));await fillPersonal()
  calls.length=0
  await click(control('Enfermedad de Fabry'));await change(control('Seleccionar síntomas presentes'),'1')
  await click(button('Guardar paciente'));await settle()
  assert.equal(calls.some((c)=>c.url.startsWith('/solicitudes-estudio')),false)
  assert.equal(location(),'/medico/pacientes/1')
})

test('con la casilla marcada y sin genes no guarda',async()=>{
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Enfermedad de Pompe'));await change(control('Seleccionar síntomas presentes'),'4')
  await click(button('Guardar paciente'));await settle()
  assert.match(container.querySelector('[role="alert"]').textContent,/solicitud inicial/)
  assert.equal(calls.some((c)=>c.url==='/patients'&&c.method==='post'),false)
})

test('la edición no muestra la solicitud inicial',async()=>{
  records=[patient()]
  await render('/medico/pacientes/1/editar')
  assert.doesNotMatch(container.textContent,/Solicitud de estudio inicial/)
})

test('la ficha ofrece solicitar un estudio con el paciente precargado',async()=>{
  records=[patient()]
  await render('/medico/pacientes/1')
  const link=[...container.querySelectorAll('a')].find((a)=>a.textContent.trim()==='Solicitar estudio')
  assert.ok(link,'No se encontró Solicitar estudio')
  assert.equal(link.getAttribute('href'),'/estudios/nuevo?paciente=1')
})


test('un apigen_code que no está en el catálogo de Apigen se trata como no vinculado y no se envía',async()=>{
  await render('/medico/pacientes/nuevo');await fillPersonal()
  await click(control('Enfermedad desvinculada'));await change(control('Seleccionar síntomas presentes'),'4')
  assert.match(container.textContent,/Enfermedad desvinculada no tiene una patología de Apigen vinculada/)
  await click(button('Guardar paciente'));await settle()
  assert.match(container.querySelector('[role="alert"]').textContent,/solicitud inicial/)
  assert.equal(calls.some((c)=>c.url==='/patients'&&c.method==='post'),false)
})
