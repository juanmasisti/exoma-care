# Ajustes para la demo: inicio del paciente, alta con solicitud inicial, Mercado Pago y mapas

Fecha: 11/12/2026. Rama: `feature/ajustes-demo-alta-paciente`, desde `develop` en `c7490a4`.
Diseño aprobado por Juan Manuel.

## Por qué

Al ensayar la demo del ciclo de vida de un estudio aparecieron cuatro problemas:

1. El paciente, al iniciar sesión o cambiar su clave inicial, cae en `/portal`: la ruta comodín de
   `App.jsx`, sin estilos, con el texto "El portal de tu perfil todavía no está disponible".
2. En la primera consulta presencial la médica registra al paciente con su sospecha y síntomas, pero
   para pedir el estudio tiene que ir a otra pantalla y volver a elegir paciente y patologías.
3. Checkout Pro se abre con `sandbox_init_point` y ahí el comprador de prueba no puede iniciar sesión.
   Con `init_point` (sin "sandbox") sí puede, y es lo que pide hoy Mercado Pago para cuentas de prueba.
4. El mapa de centros muestra tiles "403 Access blocked" de OpenStreetMap al entrar por el túnel.
   Desde localhost cargan bien; el bloqueo depende de la política de uso de OSM.

## Objetivos

- El paciente siempre entra a **Mis estudios** (`/estudios`). No existe más la pantalla `/portal`.
- Al dar de alta un paciente, la médica puede crear en el mismo formulario la **solicitud de estudio
  inicial**, con las mismas secciones que "Nueva solicitud".
- Pagar en Checkout Pro con el comprador de prueba.
- Mapas que cargan también por el túnel.

## No objetivos

- No cambia la edición de un paciente existente: la solicitud inicial solo aparece al crear.
- No se crea un estudio sin que la médica lo confirme: la sección es opcional.
- No cambia la base de datos (sin migración) ni el circuito del estudio después de `creado`.

## Enfoques considerados (punto 2)

| Enfoque | Qué implica | Decisión |
| --- | --- | --- |
| A. Encadenado | Guardar el paciente y pasar a "Nueva solicitud" precargada | Descartado: dos pantallas para la primera consulta |
| **B. Un solo formulario** | El alta de paciente incluye la solicitud inicial y se guardan juntos | **Elegido por Juan Manuel**: representa la primera consulta presencial |
| C. Estudio automático | Crear el estudio con los genes del catálogo sin mostrarlos | Descartado: pierde genes adicionales y hallazgos secundarios |

B respeta el requisito "alta del paciente y alta del estudio son operaciones distintas" (ENT pp. 2–3,
ESC 6/10) porque siguen siendo dos registros, la solicitud es opcional y se pueden pedir más estudios
después desde la ficha.

## Diseño

### 1. Inicio por rol

- Nuevo módulo `front/src/services/homeRoutes.js` con `homeFor(role)`: paciente → `/estudios`,
  médico → `/medico/pacientes`, administración → `/estudios`, bioinformático →
  `/bioinformatica/dashboard`, gerente → `/catalogo/patologias`, superadmin → `/super-admin/usuarios`.
- Lo usan `App.jsx` (home, catálogo y ruta comodín), `Login.jsx` (destino tras login),
  `ChangePassword.jsx` (destino tras cambiar la clave) y `ClinicalLayout.jsx` (logo del menú).
- La ruta comodín redirige al inicio del rol en lugar de mostrar la pantalla provisoria.
  Se eliminan `roleRoutes` de `Login.jsx` y la pantalla "Sesión iniciada".

### 2. Alta de paciente con solicitud inicial

**Frontend**

- Se extrae de `NuevaSolicitud.jsx` un componente `SeleccionGenes` con: patologías de Apigen,
  **Genes a analizar**, **Agregar genes adicionales** (con sugerencias de Apigen) y hallazgos
  secundarios. `NuevaSolicitud.jsx` (solicitud y reanálisis) y el formulario de paciente lo usan.
- `PatientForm.jsx`, solo en alta: sección **Solicitud de estudio inicial** con la casilla
  "Crear la solicitud inicial", activada por defecto. Las patologías de Apigen se marcan a partir de
  las sospechas elegidas en la ficha, usando el `apigen_code` del catálogo local; la médica puede
  cambiarlas. Si una sospecha no tiene `apigen_code`, se avisa y se elige a mano.
- Al guardar con solicitud, la app va al detalle del estudio creado; sin solicitud, a la ficha.
- `PatientDetail.jsx`: botón **Solicitar estudio** → `/estudios/nuevo?paciente=ID`.
- `NuevaSolicitud.jsx` precarga el paciente de `?paciente=ID` con `getPatient(ID)` en lugar de
  buscarlo en la primera página del listado.

**Backend**

- `POST /api/patients` acepta un campo opcional `initial_study`:
  `{pathology_codes: [..] (mín. 1), additional_genes: [..], include_secondary_findings: bool}`.
- Orden de la operación:
  1. Validar los datos y la regla clínica del paciente (como hoy).
  2. Si hay `initial_study`, resolver patologías y genes con Apigen **antes de escribir**
     (`StudyRequestService` expone un método para preparar esa parte, reutilizado por `crear`).
  3. Guardar paciente y cuenta sin confirmar la transacción (el repositorio acepta `commit=False`).
  4. Crear el estudio con el mismo `Session` de la petición y confirmar todo junto.
  5. Enviar el correo de credenciales (como hoy, después de guardar).
- Si falla Apigen o la validación del estudio, no se guarda nada y se devuelve el error.
- La respuesta suma `initial_study_id` (o `null`).

### 3. Mercado Pago

- `mercadopago_client.preference` usa `init_point`. Se mantiene la lista de dominios permitidos
  (`www.mercadopago.com.ar`, `mercadopago.com.ar`, `sandbox.mercadopago.com.ar`).
- La conciliación no cambia: ya acepta `live_mode=true` si el vendedor es usuario de prueba y el
  ambiente es `test`.

### 4. Mapas

- `CentersMap.jsx` y `RecorridoMap.jsx` usan los tiles de CARTO Voyager
  (`https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png`), con atribución a
  OpenStreetMap y CARTO.

### Documentación y pruebas

- Actualizar `docs/decisiones/004-pacientes-clinica.md`, `docs/pacientes-clinica.md` y `docs/pagos.md`.
- Back: alta sin solicitud (igual que hoy), alta con solicitud (paciente, cuenta y estudio `creado`),
  falla de Apigen sin guardar nada, solicitud con patología inexistente, URL `init_point`.
- Front: inicio por rol, destino tras login y cambio de clave, formulario con la sección inicial.
- Correr tests, lint y build de back y front.

## Decisiones que quedan al implementador

- Nombres internos de funciones y del componente compartido.
- Textos de ayuda de la sección inicial, en el mismo tono que el resto de la app.
