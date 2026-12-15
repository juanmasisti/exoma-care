# Ajustes para la demo y alta con solicitud inicial: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Paciente siempre en Mis estudios, alta de paciente con solicitud de estudio inicial opcional y atómica, Checkout Pro con `init_point` y mapas que cargan por el túnel.

**Architecture:** El front centraliza el inicio por rol en un módulo y extrae la selección de patologías y genes de `NuevaSolicitud` a un componente compartido con el formulario de paciente. El back acepta `initial_study` en `POST /api/patients`: resuelve Apigen antes de escribir y guarda paciente, cuenta y estudio en un solo commit sobre el `Session` de la petición.

**Tech Stack:** FastAPI + SQLAlchemy + pytest (back), React 19 + Vite + node:test + happy-dom (front), Leaflet.

**Spec:** `docs/superpowers/specs/2026-12-11-ajustes-demo-alta-paciente-design.md`

## Global Constraints

- Sin migraciones ni cambios de esquema.
- Inicio del paciente: `/estudios`. Ninguna navegación a `/portal`.
- La solicitud inicial solo existe en el alta (no en la edición) y es opcional: casilla "Crear la solicitud inicial", activada por defecto.
- Si falla Apigen o la validación de la solicitud inicial, no se guarda ni paciente, ni cuenta, ni estudio, y no se envía el correo.
- Checkout: `init_point`; dominios permitidos `www.mercadopago.com.ar`, `mercadopago.com.ar`, `sandbox.mercadopago.com.ar`.
- Tiles: `https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png`, atribución OpenStreetMap + CARTO.
- Textos en español rioplatense, mismo tono que la app. Comandos del back desde `back/` con `.venv/Scripts/python.exe -m pytest`; del front desde `front/` con `npm test`, `npm run lint`, `npm run build`.

## Review Focus

1. DNI o email ya registrados con `initial_study`: debe responder el conflicto de siempre y no crear ningún estudio.
2. Sospecha local sin `apigen_code`: el formulario avisa y deja elegir la patología de Apigen a mano; no envía un código vacío.
3. Médica desmarca "Crear la solicitud inicial": el alta funciona igual que hoy, sin llamar a Apigen.
4. Paciente con `must_change_password` que entra por una URL vieja (`/portal`, `/paciente/dashboard`): termina en `/estudios` después de cambiar la clave.
5. Falla el correo de credenciales después del commit: paciente y estudio quedan guardados y se informa el 503 de siempre (no se duplica nada al reintentar con otro DNI).

---

### Task 1: Inicio por rol y fin de `/portal`

**Files:**
- Create: `front/src/services/homeRoutes.js`
- Modify: `front/src/App.jsx` (home, ruta del catálogo y ruta comodín), `front/src/Login.jsx` (eliminar `roleRoutes` y el cálculo de `destination`), `front/src/features/auth/ChangePassword.jsx:25`, `front/src/components/layout/ClinicalLayout.jsx:39`
- Test: `front/tests/home-routes.test.mjs`

**Interfaces:**
- Produces: `export function homeFor(role: string | undefined): string` — `patient`→`/estudios`, `treating_physician`→`/medico/pacientes`, `lab_administrator`→`/estudios`, `bioinformatician`→`/bioinformatica/dashboard`, `medical_manager`→`/catalogo/patologias`, `super_admin`→`/super-admin/usuarios`, cualquier otro→`/`.

- [ ] **Step 1: Write the failing tests** (`home-routes.test.mjs`, con el patrón de `patients.test.mjs`: Vite SSR + happy-dom + adaptador de axios falso)
  - `homeFor` devuelve los seis destinos de arriba y `'/'` para `undefined`.
  - Login como paciente (sin `must_change_password`) → la URL final es `/estudios` y se ve "Mis estudios".
  - Paciente con sesión que navega a `/portal` y a `/paciente/dashboard` → termina en `/estudios`.
  - Paciente que completa `ChangePassword` → termina en `/estudios`.
  - El texto "El portal de tu perfil todavía no está disponible" no aparece en ninguna de esas pantallas.
- [ ] **Step 2:** `npm test -- tests/home-routes.test.mjs` → FAIL.
- [ ] **Step 3: Implementar.** `homeFor` en el módulo nuevo. `App.jsx` usa `homeFor(session?.role)`; la ruta comodín pasa a `<Navigate to={session ? homeFor(session.role) : '/'} replace />` y se borra la pantalla "Sesión iniciada"; el redirect del catálogo usa `homeFor`. `Login.jsx` navega a `homeFor(user.role)`. `ChangePassword.jsx` navega a `homeFor(session.role)`. `ClinicalLayout.jsx` usa `homeFor(session.role)` para el logo.
- [ ] **Step 4:** `npm test` (todo el front) → PASS.
- [ ] **Step 5: Commit** `feat(front): paciente entra a Mis estudios y se elimina /portal`

### Task 2: Checkout Pro con `init_point` y mapas con CARTO

**Files:**
- Modify: `back/app/infrastructure/external_services/mercadopago_client.py:49-55`, `front/src/features/logistica/turnos/CentersMap.jsx:25-27`, `front/src/features/logistica/transportista/RecorridoMap.jsx:16-18`, `docs/pagos.md`
- Test: `back/tests/test_mercadopago_client.py`

- [ ] **Step 1: Write the failing tests**
  - `test_preference_uses_init_point`: respuesta `{'id':'pref-1','init_point':'https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=p','sandbox_init_point':'https://sandbox.mercadopago.com.ar/...'}` → `checkout_url` es la de `init_point`.
  - `test_preference_rejects_foreign_host`: `init_point` en `https://evil.example/...` → `ExternalServiceError`.
  - Ajustar el fake existente (línea 12) para que devuelva `init_point`.
- [ ] **Step 2:** `pytest tests/test_mercadopago_client.py -v` → FAIL.
- [ ] **Step 3: Implementar.** `preference` lee `data.get('init_point')`; resto de la validación igual. En los dos mapas, reemplazar la URL de tiles y la atribución por `'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>'`, con `subdomains: 'abcd'`. En `docs/pagos.md`, explicar que el checkout de prueba se abre en `www.mercadopago.com.ar` y se inicia sesión con el comprador de prueba.
- [ ] **Step 4:** `pytest tests/test_mercadopago_client.py tests/test_payment_checkout.py tests/test_payment_api.py -v` → PASS; `npm test` → PASS.
- [ ] **Step 5: Commit** `fix(pagos,mapas): checkout con init_point y tiles de CARTO`

### Task 3: Back — alta de paciente con `initial_study` atómica

**Files:**
- Modify: `back/app/use_cases/study_requests.py` (nuevo método y `crear` lo reutiliza), `back/app/infrastructure/repositories/sqlalchemy_patient_repository.py:83-140` (parámetro `commit`), `back/app/domain/interfaces/patient_repository.py`, `back/app/use_cases/patients.py:45-60`, `back/app/api/routes/patients.py` (schema y `create_patient`)
- Test: `back/tests/test_patient_api.py`, `back/tests/test_study_request_use_cases.py`

**Interfaces:**
- Produces:
  - `StudyRequestService.preparar_estudio(pathology_codes: Iterable[str], additional_genes: Iterable[str]) -> tuple[list[PathologyRef], tuple[GeneRef, ...]]` (async; valida códigos y genes contra Apigen, no escribe). `crear` la usa.
  - `StudyRequestService.crear_preparado(*, physician_id: int, patient_id: int, pathologies, genes, include_secondary_findings: bool, commit: bool = True) -> dict` (crea con el repo, confirma solo si `commit`).
  - `PatientRepository.save(..., commit: bool = True)` y `PatientClinicalService.save(..., commit: bool = True)`: con `commit=False` hacen `flush` y dejan la transacción abierta; los errores de integridad se traducen igual.
  - Schema `InitialStudyRequest {pathology_codes: list[str] (1–20), additional_genes: list[str] (≤200), include_secondary_findings: bool = False}`, `PatientRequest.initial_study: InitialStudyRequest | None = None` solo en alta (`PatientUpdateRequest` lo prohíbe).
  - `PatientResponse.initial_study_id: int | None`.
- Consumes: `get_study_request_service` (`back/app/api/study_dependencies.py:68`), que comparte el `Session` de la petición.

- [ ] **Step 1: Write the failing tests** (`test_patient_api.py`; el fixture suma `app.dependency_overrides[get_apigen_client] = lambda: FakeGeneCatalog()` de `study_request_fakes.py`)
  - `test_create_without_initial_study_keeps_current_behavior`: respuesta 201 con `initial_study_id is None`, 0 filas en `studies`.
  - `test_create_with_initial_study_creates_patient_account_and_study`: `initial_study={"pathology_codes":["FABRY"],"additional_genes":["EXTRA1"],"include_secondary_findings":True}` → 201, `initial_study_id` existe, el estudio está en `creado`, pertenece al paciente y al médico 1, genes `{"GLA","EXTRA1"}`, se envió 1 correo.
  - `test_initial_study_with_unknown_pathology_saves_nothing`: `pathology_codes:["NO-EXISTE"]` → 4xx, 0 pacientes, 0 usuarios con ese email, 0 estudios, 0 correos.
  - `test_initial_study_apigen_failure_saves_nothing`: el fake lanza `ExternalServiceError` en `listar_patologias` → 503, nada guardado, 0 correos.
  - `test_duplicate_dni_with_initial_study_creates_no_study` (Review Focus 1): 409 y 0 estudios.
  - `test_update_rejects_initial_study`: `PUT` con `initial_study` → 422.
  - En `test_study_request_use_cases.py`: `test_crear_still_validates_with_preparar_estudio` (crear con código desconocido sigue fallando con el mismo mensaje).
- [ ] **Step 2:** `pytest tests/test_patient_api.py tests/test_study_request_use_cases.py -v` → FAIL.
- [ ] **Step 3: Implementar.** `create_patient`: (1) `service.evaluate` como hoy dentro de `save`; (2) si hay `initial_study`, `await studies.preparar_estudio(...)` **antes** de guardar; (3) `service.save(..., commit=False)`; (4) `studies.crear_preparado(..., commit=False)`; (5) `session.commit()`; ante cualquier excepción de (3)–(5), `session.rollback()` y traducir el error con los handlers existentes (`clinical_error`, `to_http_error`); (6) enviar el correo como hoy. Sin `initial_study`, el camino actual no cambia.
- [ ] **Step 4:** `pytest` completo del back → PASS.
- [ ] **Step 5: Commit** `feat(pacientes): alta con solicitud de estudio inicial en una transacción`

### Task 4: Front — componente compartido de patologías y genes

**Files:**
- Create: `front/src/features/estudios/SolicitudGenes.jsx`, `front/src/features/estudios/genes.js`
- Modify: `front/src/features/estudios/NuevaSolicitud.jsx`
- Test: `front/tests/nueva-solicitud.test.mjs`

**Interfaces:**
- Produces:
  - `genes.js`: `export function selectedGenes({ catalog, codes, extraGenes, analyzed }): { catalogGenes: string[], skippedGenes: string[], extras: string[], totalGenes: number }` (misma lógica que hoy en `NuevaSolicitud.jsx:79-88`).
  - `SolicitudGenes` (controlado): props `{ catalog, catalogError, codes, onCodesChange, extraGenes, onExtraGenesChange, secondary, onSecondaryChange, analyzed = new Set(), firstNumber = 2, pathologiesOptional = false, idPrefix = 'est' }`. Renderiza las tarjetas "N. Patologías sospechadas" y "N+1. Genes a analizar" (con "Agregar genes adicionales", sugerencias de `searchGenes` y hallazgos secundarios), con los textos actuales.
- [ ] **Step 1: Write the failing tests** (`nueva-solicitud.test.mjs`)
  - Con `?paciente=7`, la página pide `GET /patients/7` y muestra el chip del paciente aunque `/patients` (listado) no lo devuelva.
  - Marcar FABRY muestra GLA en "Genes a analizar"; agregar `EXTRA1` y crear envía `{patient_id:7, pathology_codes:['FABRY'], additional_genes:['EXTRA1'], include_secondary_findings:false}`.
  - Reanálisis (`/estudios/3/reanalisis`) sigue mostrando "Ya analizados" y no ofrece genes ya analizados.
- [ ] **Step 2:** `npm test -- tests/nueva-solicitud.test.mjs` → FAIL (por el `?paciente`).
- [ ] **Step 3: Implementar.** Mover el estado de sugerencias y el render de las tarjetas 2 y 3 a `SolicitudGenes`; `NuevaSolicitud` conserva paciente, resumen y envío, y usa `selectedGenes`. El preset hace `getPatient(Number(params.get('paciente')))` una vez y llama a `setPatient`.
- [ ] **Step 4:** `npm test` y `npm run lint` → PASS.
- [ ] **Step 5: Commit** `refactor(estudios): selección de genes compartida y precarga del paciente`

### Task 5: Front — formulario de alta con solicitud inicial y botón en la ficha

**Files:**
- Modify: `front/src/features/pacientes/PatientForm.jsx`, `front/src/features/pacientes/PatientDetail.jsx`, `front/src/features/pacientes/patients.css` (solo si hace falta espaciado)
- Test: `front/tests/patients.test.mjs`

**Interfaces:**
- Consumes: `SolicitudGenes`, `selectedGenes` (Task 4); `getPathologyCatalog` de `features/estudios/api.js`; respuesta `initial_study_id` (Task 3); catálogo local con `apigen_code` (ya expuesto por `GET /pathologies`).

- [ ] **Step 1: Write the failing tests** (`patients.test.mjs`; el catálogo de prueba suma `apigen_code:'FABRY'` a Fabry y deja Pompe sin código; el adaptador responde `/solicitudes-estudio/catalogo`)
  - Alta: aparece "Solicitud de estudio inicial" con la casilla marcada; al elegir Fabry como sospecha, FABRY queda marcada en Apigen y GLA en "Genes a analizar".
  - Elegir Pompe (sin `apigen_code`) muestra un aviso para elegir la patología a mano y no marca nada (Review Focus 2).
  - Guardar con la casilla marcada envía `initial_study` con `pathology_codes:['FABRY']`, `additional_genes` y `include_secondary_findings`, y con respuesta `initial_study_id: 9` navega a `/estudios/9`.
  - Guardar con la casilla desmarcada no envía `initial_study`, no pide el catálogo de Apigen y navega a la ficha (Review Focus 3).
  - Con la casilla marcada y 0 genes, "Guardar" muestra el error y no llama a la API.
  - Edición (`/medico/pacientes/1/editar`): no aparece la sección.
  - Ficha: el botón "Solicitar estudio" enlaza a `/estudios/nuevo?paciente=1`.
- [ ] **Step 2:** `npm test -- tests/patients.test.mjs` → FAIL.
- [ ] **Step 3: Implementar.** Estado `initialStudy = { enabled: true, codes, extraGenes, secondary }`. Las sospechas cambian `codes` solo mientras la médica no los haya editado a mano (comparación por `apigen_code`, sin distinguir mayúsculas). El catálogo de Apigen se carga solo en alta y con la casilla marcada. El aviso de alta deja de decir "El alta no creó un estudio" cuando sí se creó. El texto de ayuda de la sección: "Se crea junto con el paciente. Si preferís pedirlo después, desmarcá la casilla."
- [ ] **Step 4:** `npm test`, `npm run lint`, `npm run build` → PASS.
- [ ] **Step 5: Commit** `feat(pacientes): solicitud inicial en el alta y botón Solicitar estudio`

### Task 6: Documentación y verificación final

**Files:**
- Modify: `docs/decisiones/004-pacientes-clinica.md` (nueva sección "Actualización 11/12/2026: solicitud inicial en el alta", con el porqué y el requisito ENT pp. 2–3 / ESC 6/10), `docs/pacientes-clinica.md` (contrato de `initial_study` e `initial_study_id`)

- [ ] **Step 1:** Escribir los cambios de documentación.
- [ ] **Step 2:** `.venv/Scripts/python.exe -m pytest` en `back` → todos PASS.
- [ ] **Step 3:** `npm test && npm run lint && npm run build` en `front` → PASS.
- [ ] **Step 4:** Prueba manual en la app: alta con solicitud → estudio `creado`; login de paciente → `/estudios`; mapa de centros visible.
- [ ] **Step 5: Commit** `docs(pacientes): solicitud inicial en el alta`
