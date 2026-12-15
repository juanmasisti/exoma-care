# Data warehouse

Base aparte para responder preguntas de gestión (por ejemplo, "¿qué centro remuestrea más?") sin tocar la
base operativa. La llena un ETL y la consulta la pantalla **Indicadores** (gerente médico y super admin).

```
exoma_care.db  ──(solo lectura)──►  ETL (python -m etl)  ──►  warehouse.db  ──►  API /api/indicadores  ──►  Recharts
  la operativa                     extract → staging →        estrella:            solo gerente y
                                   transform → load           dims + facts         super admin
```

## Piezas

| Pieza | Dónde |
|---|---|
| Configuración (`WAREHOUSE_DATABASE_URL`, por defecto `sqlite:///./warehouse.db`) | `back/app/config.py` |
| Conexión y `WarehouseBase` (Base propia, Alembic no la ve) | `back/app/infrastructure/warehouse/session.py` |
| Tablas: `etl_runs`, `dim_fecha`, `dim_centro`, `dim_paciente`, `dim_medico`, `dim_patologia`, `fact_muestra`, `fact_estado`, `fact_resultado` y las de [estudios y pagos](warehouse-estudios-pagos.md) | `back/app/infrastructure/warehouse/models.py` |
| ETL: extract, staging, dimensiones y hechos de logística (muestras y tramos) | `back/etl/` |
| Clave de fecha (`fecha_id`, AAAAMMDD) | `back/app/domain/entities/indicators.py` |
| Contrato, repositorio, servicio y rutas | `domain/interfaces/indicators_repository.py`, `infrastructure/warehouse/repository.py`, `use_cases/indicators.py`, `api/routes/indicators.py` |
| Pantalla | `front/src/features/indicadores/` |

## Endpoints

| Método | Ruta | Roles | Devuelve |
|---|---|---|---|
| GET | `/api/indicadores/estado` | gerente, super admin | Última corrida del ETL (`status`, `finished_at`, `detail`) o `null` |
| GET | `/api/indicadores/provincias` | gerente, super admin | Provincias con centros, para el filtro |
| GET | `/api/indicadores/resumen` | gerente, super admin | Números grandes: `muestras`, `tasa_remuestreo`, `estudios`, `dias_punta_a_punta`, `ingresos_usd_cents`, `ingresos_ars_cents` |
| GET | `/api/indicadores/remuestreo-por-centro` | gerente, super admin | Por centro: `nombre`, `provincia`, `total`, `descartadas`, `porcentaje` (mayor primero) |
| GET | `/api/indicadores/estudios-por-mes` y 12 más de estudios y pagos | gerente, super admin | Ver [estudios y pagos](warehouse-estudios-pagos.md#endpoints) |
| GET | `/api/indicadores/resultados-por-patologia` | gerente, super admin | Por patología: `codigo`, `patologia`, `con_resultado`, `positivos`, `porcentaje` de positivos (pregunta 20) |
| GET | `/api/indicadores/tiempos-bioinformaticos` | gerente, super admin | Por etapa bio: `estado`, `promedio_horas`, `horas_total`, `tramos` desde `fact_estado` (pregunta 5, parte bio) |
| GET | `/api/indicadores/pompe-urgente` | gerente, super admin | `grupo` (Pompe urgente o Resto), `estudios`, `dias_promedio` de la solicitud al resultado (pregunta 7). Urgente: Pompe en menor de 4 meses, la misma regla que los lotes |
| GET | `/api/indicadores/estudios-por-medico`, `/patologias-por-edad` | gerente, super admin | Ver [demanda clínica](warehouse-clinica.md#indicadores) |
| GET | `/api/indicadores/tiempos-logisticos` | gerente, super admin | Por etapa, de pago a envío: `etapa`, `nombre`, `promedio_horas`, `tramos`, `cuello_de_botella` (pregunta 5, parte logística). Ver [tiempos en logística](#tiempos-en-logística) |
| POST | `/api/indicadores/actualizar` | super admin | Vuelve a correr el ETL y devuelve la corrida nueva (botón "Actualizar datos"). 409 si ya hay una corriendo; 500 si falla (queda en `etl_runs`) |

Los endpoints con datos aceptan `?desde=&hasta=&provincia=` (fechas `AAAA-MM-DD`); `desde` posterior a
`hasta` da 422.

## Cómo correr el ETL

Desde `back/`:

```powershell
.\.venv\Scripts\python.exe -m etl
```

Imprime las filas cargadas, por ejemplo `{'fact_muestra': 37}`. Es una recarga completa: se puede correr
las veces que haga falta y da lo mismo. `warehouse.db` no se sube (`*.db` está en el `.gitignore`) y se
puede borrar: la próxima corrida la rearma.

El super admin también puede correrlo desde la pantalla con **Actualizar datos**: hace la misma recarga y
los paneles vuelven a pedir sus datos. Mientras corre, los indicadores pueden responder vacíos o fallar
unos segundos (las tablas se rearman); por eso el botón no está para el gerente, que solo consulta.

## Cómo sumar una fact nueva

1. Si necesita tablas de la operativa, agregarlas a `TABLAS` en `etl/staging.py`.
   Para tablas con proyección en `COLUMNAS`, agregar allí solo los campos necesarios.
2. Si necesita una dimensión nueva, agregarla en `models.py` y cargarla en `etl/dimensions.py`.
3. Agregar la fact en `models.py` y cargarla en `etl/facts_<area>.py`.
4. Llamar a esa carga en `correr_etl` (`etl/__main__.py`).
5. Sumar el método al Protocol, al repositorio, al servicio y el endpoint en `routes/indicators.py`.
6. Agregar el panel en `front/src/features/indicadores/paneles/` y una línea en `Indicadores.jsx`.
7. Agregar un test con el mismo molde que `tests/test_warehouse.py` (fixtures en `tests/warehouse_setup.py`).

## Cómo sumar un panel

- **Back:** el método en el Protocol (`indicators_repository.py`); en el repositorio, la consulta pasada por
  `filtrar(consulta, columna_fecha, filtros)` para que respete fecha y provincia; el método en el servicio; y el
  endpoint en `routes/indicators.py` con `filtros: Filtros = Depends(get_filtros)` y `require_roles` de gerencia.
- **Front:** el panel en `front/src/features/indicadores/paneles/` con `useIndicador('nombre-del-endpoint',
  filtros, version)` y `<Panel>`; una línea en `PANELES` de `Indicadores.jsx`. Los números grandes van en
  `resumen` (servicio) y en `TARJETAS` (`Tarjetas.jsx`).
- **Regla:** siempre agregar al final de las listas (`PANELES`, `TARJETAS`, Protocol, rutas), sin reordenar,
  así no hay conflictos entre áreas.

Reglas: sin datos personales en dims ni facts (lo chequea un test), fechas pasadas de UTC a hora argentina
con `TIMEZONE`, y estados comparados con los enums del dominio.

## Dimensiones clínicas compartidas

La carga incluye perfiles demográficos (`dim_paciente`), médicos solicitantes
(`dim_medico`) y patologías observadas en solicitudes (`dim_patologia`). Se cargan en
`etl/dimensions_clinica.py` y sus conteos aparecen en el resumen de cada corrida.

Ver [diccionario, indicadores y pruebas de demanda clínica](warehouse-clinica.md)
antes de conectarlas a nuevas facts. El cargador devuelve las claves por estudio que usa
`fact_estudio`; los indicadores de médicos y de patologías por edad leen esa fact.

## Estudios y pagos

`fact_estudio`, `estudio_patologia`, `fact_pago`, `dim_obra_social`, `dim_medio_pago` y las filas de
estudios de `fact_estado`. Ver [estudios y pagos](warehouse-estudios-pagos.md). Para tener datos de varios
meses en la demo: `python -m seeders indicadores` (lo corre también `python -m seeders`) y después
`python -m etl`.

## Tiempos en logística

Pregunta 5, parte logística: cuánto tarda en promedio cada tramo, de pago a envío al laboratorio, y cuál es
el más lento (cuello de botella). Junto con [tiempos en bioinformática](#endpoints) cubre todo el circuito.

| Etapa | Fila de `fact_estado` | Termina cuando |
|---|---|---|
| Pago → turno | estudio en `pagado` o `autorizado` (carga de estudios) | el estudio cambia de estado (saca turno) |
| Turno → extracción | estudio en `turno_sacado`, desde `audit_log` | la muestra queda lista para retirar |
| Extracción → retiro | muestra en `ready_for_pickup`, desde `sample_events` | el transportista la retira |
| Retiro → llegada | muestra en `with_transporter` | llega al laboratorio |
| Llegada → lote | muestra en `received` | entra a un lote |
| Lote → envío | muestra en `in_sample_set` | el lote viaja al laboratorio de secuenciación |

- Cada fila es un paso por un estado: entra con un cambio y sale con el siguiente. Si todavía no salió,
  `horas` queda vacía y no cuenta en el promedio (`tramos` son solo los terminados).
- Una muestra descartada o remuestreada aporta los tramos que alcanzó a hacer.
- El promedio de una etapa es horas totales sobre tramos (pagado y autorizado pesan por tramo, no por estado).
- Fecha del filtro: el día en que entró al estado, en hora argentina. Provincia: la del centro de la muestra o
  del último turno del estudio.
- Carga: `cargar_fact_estado_logistica` en `etl/facts_logistica.py`; etapas en
  `domain/entities/indicators_logistica.py`; consulta, servicio y ruta en los archivos `*_logistica.py`.

