# Arquitectura

Visión general de cómo está construido Exoma Care: piezas, capas, datos, integraciones y decisiones
transversales. El detalle de cada módulo está en su documento (ver [Documentos por módulo](#documentos-por-módulo)).

## Vista general

```text
                       Navegador (React + Vite)
                                │  HTTP JSON, /api, JWT Bearer
                                ▼
                 Backend FastAPI (una sola aplicación)
   rutas (api/routes) → casos de uso (use_cases) → dominio (entities, interfaces)
                                │                         ▲
                                ▼                         │ implementan
                     infraestructura: repositorios SQLAlchemy, clientes HTTP, PDF, seguridad
                        │                              │
                        ▼                              ▼
              exoma_care.db (SQLite)          APIs externas (SNOMED, CDSS, Apigen,
                        │                     cupones, obras sociales, Mercado Pago,
              ETL (python -m etl, solo        ARCA, GenLab, notificaciones, FedEx,
              lectura)                        recorridos, familiograma)
                        ▼
              warehouse.db (SQLite, estrella) → /api/indicadores → tablero
```

Es un **monolito modular**: un frontend y un backend que se despliega como una sola aplicación,
organizada por áreas funcionales. Los servicios de terceros tienen su propio despliegue; consumirlos
no convierte a los módulos internos en microservicios.

## Frontend

| Aspecto | Implementación |
|---|---|
| Stack | React 19, Vite, React Router 7, Axios, Recharts (indicadores), Leaflet (mapas), lucide-react (íconos) |
| Organización | Por funcionalidad en `front/src/features/` (`pacientes`, `patologias`, `estudios`, `logistica`, `bioinformatica`, `chatbot`, `indicadores`, `admin`, `auth`) y layout compartido en `components/` |
| Estado | Estado local con hooks (`useState`, `useEffect`, `useMemo`). La sesión es un store mínimo (`services/session.js`) leído con `useSyncExternalStore`; no se usa Redux |
| HTTP | Instancia de Axios (`services/api.js`) con `baseURL: /api`: agrega `Authorization: Bearer`, y ante un 401 cierra la sesión. `errorMessage()` traduce el `detail` del backend |
| Rutas y roles | `App.jsx` define las rutas y qué roles entran a cada una. Es solo navegación: el backend vuelve a controlar permisos |
| Sesión | `sessionStorage` (una sesión por pestaña, útil para probar varios roles a la vez) |
| Desarrollo | Vite sirve en `localhost:5173` y redirige `/api` a `127.0.0.1:8000` |

## Backend

Capas, de afuera hacia adentro (`back/app/`):

| Capa | Carpeta | Responsabilidad |
|---|---|---|
| HTTP | `api/routes`, `api/*_dependencies.py` | Esquemas Pydantic de entrada y salida, autenticación y roles con `Depends`, traducción de errores de negocio a códigos HTTP |
| Casos de uso | `use_cases` | Coordinan una acción completa (dar de alta un paciente, conciliar un pago, recibir una muestra) y deciden cuándo confirmar la transacción |
| Dominio | `domain/entities`, `domain/interfaces`, `domain/dtos` | Reglas y valores del negocio (estados, precios, criterios clínicos, días hábiles) y contratos (`Protocol`) de lo que los casos de uso necesitan |
| Infraestructura | `infrastructure` | Implementaciones concretas: modelos y repositorios SQLAlchemy, clientes HTTP de proveedores, PDF (fpdf2), seguridad (JWT, Argon2), warehouse |

Las dependencias se arman en los módulos `*_dependencies.py`: una ruta recibe un caso de uso ya
construido con su repositorio y sus clientes. En los tests se reemplazan por dobles con
`app.dependency_overrides`. La separación no es perfecta en todo el código (hay rutas simples que usan
la sesión directamente), pero las reglas de negocio no dependen de FastAPI ni de HTTP.

### Seguridad

- **Autenticación:** `POST /api/auth/login` verifica la contraseña contra su hash Argon2 y devuelve un JWT
  firmado (HS256, 24 h). Cada pedido verifica firma y vencimiento y vuelve a leer el usuario de la base,
  así el rol vigente es el de la base y no el del token.
- **Primer ingreso:** un usuario con `must_change_password` solo puede usar el endpoint de cambio de
  contraseña hasta cambiarla.
- **Autorización:** `require_roles(...)` por endpoint y, en los casos de uso, control de pertenencia (un
  paciente solo ve sus estudios; un médico, los que él solicitó). La ficha clínica la ven el médico que dio de
  alta al paciente y los médicos que el paciente autorizó en «Mis médicos» (decisión 025).
- **Integraciones entrantes:** el aviso de extracción usa un secreto compartido (`X-Webhook-Secret`) y el
  webhook de Mercado Pago, la firma del proveedor; en los dos casos el backend verifica antes de actuar.
- **Secretos:** solo en `back/.env` (plantilla en `.env.example`), nunca en el frontend ni en Git.

## Datos

| Base | Contenido | Esquema |
|---|---|---|
| `back/exoma_care.db` (operativa) | Usuarios, pacientes y clínica, catálogo, estudios, presupuestos, cobertura, pagos y facturas, turnos, muestras, transporte, lotes, auditoría, avisos | SQLAlchemy + migraciones Alembic (`back/migrations/versions`) |
| `back/warehouse.db` (analítica) | Esquema estrella: dimensiones (`dim_fecha`, `dim_centro`, `dim_paciente`, `dim_medico`, `dim_patologia`, …) y hechos (`fact_muestra`, `fact_estudio`, `fact_pago`, `fact_estado`, `fact_resultado`) | Lo recrea el ETL en cada corrida; sin Alembic |

- **Migraciones:** cada cambio de esquema es una revisión Alembic versionada; `python -m seeders` las
  aplica antes de cargar los datos de demo.
- **IDs sin reutilizar** (`AUTOINCREMENT`) en las tablas cuyos ids forman parte de claves de idempotencia.
- **Auditoría:** `audit_log` se llena con listeners de SQLAlchemy para una lista explícita de tablas
  (logística y estados), en la misma transacción que el cambio.
- **Concurrencia:** versión esperada en la ficha clínica (409 si cambió), `UPDATE` condicionados al
  estado en las transiciones (tomar un análisis, recibir datos, reintentar una factura) y restricciones
  únicas (turnos, operaciones financieras, avisos de extracción).

## Ciclo de un estudio

```text
creado → pendiente_pago | pendiente_autorizacion → pagado | autorizado (o rechazado)
  → turno_sacado → listo_para_retirar (o requiere_remuestreo por falta de calidad → nuevo turno)
  → en_viaje_a_corea → en_area_bioinformatica → en_analisis → resultado_disponible
```

La muestra tiene su propio ciclo (`ready_for_pickup → with_transporter → received → in_sample_set →
in_transit_to_sequencing_lab`, o `discarded`) y cada cambio queda en `sample_events`. Un reanálisis es
un estudio nuevo vinculado (`original_study_id`) que pasa directo a bioinformática.

## Integraciones

| Servicio | Uso | Cliente |
|---|---|---|
| SNOMED | Búsqueda de síntomas | `external_services/snomed_client.py` |
| CDSS | Criterios por patología y orientación clínica | `cdss_client.py` |
| Apigen | Patologías genéticas, genes, variantes, diagnóstico y hallazgos | `apigen_client.py` |
| Familiograma | SVG del árbol familiar, convertido a PDF | `familiogram_client.py` |
| Cupones (API propia del grupo, Supabase) | Generación, asignación y canje | `cupones_client.py` |
| Obras sociales | Solicitud y resolución de cobertura | `obras_sociales_client.py` |
| Mercado Pago | Checkout, consulta de pagos y webhook | `mercadopago_client.py` |
| ARCA (Afip SDK, modo desarrollo) | Factura C al confirmarse un pago | `arca_client.py` |
| Notificaciones | Correos de credenciales, remuestreo y resultado | `notification_client.py` |
| Recorridos y FedEx | Orden del día optimizada y retiro del envío | `adapters/route_optimizer_client.py`, `adapters/fedex_client.py` |
| Ministerio de Salud | Autorización del envío (simulada) | `adapters/simulated_health_ministry.py` |
| GenLab | Chatbot informativo para pacientes | `infrastructure/genlab_chatbot.py` |

Todas se consumen con HTTPX desde el backend, con credenciales del servidor y tiempos límite. Una
llamada externa no participa de la transacción local: por eso los flujos sensibles (pagos, facturas,
correos) usan referencias e idempotencia, conciliación o reintento explícito.

## Pruebas y calidad

| Lado | Herramientas | Comando (desde la carpeta) |
|---|---|---|
| Backend | pytest con bases SQLite temporales y dobles de los clientes externos | `python -m pytest -q` |
| Frontend | Node Test Runner + happy-dom (render real de componentes) y Oxlint | `npm test`, `npm run lint`, `npm run build` |

El trabajo se integra por pull request a `develop`; `main` recibe versiones revisadas. No hay CI ni
contenedores versionados: las verificaciones se corren localmente antes de cada PR.

## Decisiones transversales

| Decisión | Motivo | Costo aceptado |
|---|---|---|
| Monolito modular | Un solo despliegue y transacciones locales; las áreas se separan por carpetas y contratos | Escala como una sola unidad |
| SQLite | Sin servidor de base; cada integrante tiene su archivo y el seed lo reproduce | Escrituras concurrentes limitadas; para producción convendría PostgreSQL |
| Alembic | Esquema versionado y reproducible en todas las máquinas | Hay que ordenar migraciones al integrar ramas |
| Reglas en el backend | Precio, permisos y transiciones no dependen de lo que mande el navegador | El frontend repite algunas validaciones solo para la experiencia |
| Integraciones detrás de contratos | Los casos de uso no conocen HTTP; en los tests se reemplazan por dobles | Más archivos por integración |
| Warehouse aparte con ETL de recarga completa | Las consultas de gestión no cargan la operativa y el ETL es idempotente | Datos al momento de la última corrida, no en vivo |
| Sin Redux ni SDK de proveedores | El estado es local por pantalla y HTTPX ya cubre las integraciones | Algunas pantallas grandes concentran mucho estado |

Las decisiones de cada incremento están en [decisiones](decisiones).

## Documentos por módulo

- [Pacientes e historia clínica](pacientes-clinica.md), [información familiar](informacion-familiar.md),
  [catálogo de patologías](catalogo-patologias.md) e [integraciones clínicas](integraciones-clinicas.md).
- [Pagos y facturación](pagos.md), [logística](logistica.md) y [chatbot](chatbot.md).
- [Data warehouse](warehouse.md): [estudios y pagos](warehouse-estudios-pagos.md) y [demanda clínica](warehouse-clinica.md).
- [Datos y cuentas de demo](seed-datos-demo.md).
