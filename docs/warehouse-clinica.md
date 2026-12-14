# Demanda clínica en el warehouse

## Alcance

Área de demanda clínica: dimensiones `dim_paciente`, `dim_medico` y `dim_patologia`, y
las preguntas **2** (¿qué médicos derivan más estudios?) y **4** (¿qué patologías se
piden más según el rango de edad del paciente?) del plan del data warehouse.

El ETL carga las dimensiones desde la operativa sin consultar APIs externas
(`back/etl/dimensions_clinica.py`, invocado desde `correr_etl`). Los indicadores leen
`fact_estudio` y su puente `estudio_patologia`, del área de estudios y pagos
([warehouse-estudios-pagos](warehouse-estudios-pagos.md)): no hay una fact propia.

## Piezas

| Pieza | Dónde |
|---|---|
| Rangos de edad y topes de los gráficos | `back/app/domain/entities/indicators_clinica.py` |
| Carga de las dimensiones | `back/etl/dimensions_clinica.py` |
| Consultas (mezcla de `SQLAlchemyIndicatorsRepository`) | `back/app/infrastructure/warehouse/repository_clinica.py` |
| Servicio (mezcla de `IndicatorsService`) | `back/app/use_cases/indicators_clinica.py` |
| Rutas | `back/app/api/routes/indicators_clinica.py` |
| Paneles | `front/src/features/indicadores/paneles/` (`EstudiosPorMedico.jsx`, `PatologiasPorEdad.jsx`, `rangosEdad.js`, lista en `demandaClinica.js`) |
| Pruebas | `back/tests/test_etl_clinica.py`, `back/tests/test_indicadores_demanda.py`, `front/tests/indicadores-demanda.test.mjs` |

## Fuentes y reglas

| Fuente operativa | Columnas copiadas a staging | Uso |
|---|---|---|
| `patients` | `id`, `fecha_nacimiento` | Edad al solicitar el estudio |
| `users` | `id`, `specialty` | Médico solicitante y especialidad |
| `studies` | `id`, `patient_id`, `physician_id`, `created_at` | Contexto y fecha de solicitud |
| `study_pathologies` | `study_id`, `code`, `name` | Patologías solicitadas |

La lista `COLUMNAS` de `etl/staging.py` evita copiar automáticamente nuevas columnas
de estas tablas. No se extraen contraseñas, nombres de pacientes, DNI, contactos,
resúmenes clínicos, familiares ni resultados genéticos. Los nuevos campos necesarios
para otras facts deben agregarse explícitamente a esa lista.

Staging sí contiene identificadores de origen y fecha de nacimiento. Es una capa
interna sensible, no anónima: no debe exponerse en endpoints ni compartirse como
archivo de demo. Los tests comprueban su proyección de columnas. La fecha de
nacimiento no se carga en dimensiones ni hechos.

## Diccionario y grano

**Grano** significa qué representa exactamente una fila.

| Tabla | Grano | Columnas |
|---|---|---|
| `dim_paciente` | Un perfil de rango de edad y provincia, compartido por varios pacientes | `id` sustituto; `rango_edad`; `orden_edad` para ordenar gráficos; `provincia` |
| `dim_medico` | Un médico referenciado como solicitante, más una fila sin médico informado | `id` sustituto; `medico_origen_id` nullable y único; `etiqueta`; `especialidad` |
| `dim_patologia` | Un código Apigen registrado en las solicitudes | `id` sustituto; `codigo` único; `nombre` |

### Pacientes: perfil demográfico

Rangos: **0–5, 6–11, 12–17, 18–39, 40–59, 60+ y Sin información**. Se cargan las siete
categorías aunque alguna no tenga solicitudes. La edad se calcula en años cumplidos
en el día argentino de creación del estudio. Un nacimiento ausente, inválido o
posterior a esa fecha produce “Sin información”. No se convierte en edad cero.

No se guarda el identificador del paciente en esta dimensión. Dos pacientes del
mismo rango comparten una fila; un mismo paciente puede apuntar a perfiles distintos
en estudios de diferentes años. Por eso `COUNT(dim_paciente)` **no cuenta pacientes**.
El diseño sirve para contar estudios por perfil, no pacientes únicos.

La ficha operativa no registra provincia de residencia: por ahora es “Sin información”.
El filtro de provincia usa la provincia del centro (`dim_centro`), una dimensión
geográfica diferente que no se presenta como residencia. `fact_estudio.centro_id` es el
centro del último turno del estudio; un estudio sin turno no tiene provincia y queda
fuera cuando se filtra por una.

### Médicos: solicitante, no creador del paciente

La referencia es `studies.physician_id`, no `patients.created_by_physician_id`.
Un estudio sin médico apunta a “Sin médico informado”. Si existe referencia pero el
usuario ya no está, se conserva el identificador con especialidad desconocida.
Un cambio de rol actual no elimina sus solicitudes históricas.

Se usa la etiqueta “Médico #ID”, sin nombres ni matrícula. Es **seudonimización**, no
anonimización irreversible: el ID de origen permite relacionarlo con la operativa.
La especialidad es la actual en cada recarga; no hay historial de sus modificaciones.

### Patologías: demanda, no diagnóstico

Se usa `study_pathologies`: el conjunto elegido al solicitar el estudio. No se usa
`studies.codigo_patologia`, que se actualiza al registrar el resultado bioinformático,
ni la sospecha actual del paciente, que puede cambiar después de la solicitud.

Los códigos distinguen patologías aunque tengan igual nombre. Para un mismo código
se utiliza la última denominación registrada, ordenando por creación e ID del estudio.
Es una dimensión de estado actual reconstruida en cada ETL, sin versionado de nombres.
Su alcance son las patologías observadas en solicitudes; no es una sincronización del
catálogo clínico completo ni requiere acceso a Apigen, CDSS o SNOMED durante la carga.

Los estudios sin patologías asociadas conservan un conjunto vacío. Pueden ser pedidos
por genes o registros históricos incompletos: no se inventa una patología ni se
clasifican automáticamente como “estudios sanos”. Un código vacío en una asociación
existente provoca error del ETL en lugar de agruparlo silenciosamente.

## Contrato con la fact de estudios

`cargar_dimensiones_clinicas(session, estudios=None)` carga las dimensiones **una sola
vez por recarga** y devuelve, por `studies.id` de la operativa, un `ContextoEstudio`
con `fecha_id`, `paciente_id` (perfil de `dim_paciente`, no `patients.id`), `medico_id`
(`dim_medico.id`, no `users.id`) y `patologia_ids`. `cargar_fact_estudio` usa ese
retorno para escribir una fila por estudio y sus pares del puente `estudio_patologia`.
Todas las facts usan las claves sustitutas de la misma recarga.

## Indicadores

Todos `GET`, para gerente médico y super admin, con `?desde=&hasta=&provincia=`. La fecha
que filtra es el día argentino de la solicitud. Devuelven filas listas para el gráfico.

| Ruta | Pregunta | Devuelve |
|---|---|---|
| `/api/indicadores/estudios-por-medico` | 2 | Los 10 médicos con más estudios: `etiqueta`, `especialidad`, `estudios`, `reanalisis` |
| `/api/indicadores/patologias-por-edad` | 4 | Las 8 patologías más pedidas: `codigo`, `nombre`, `total` y un campo por rango (`edad_0_5` … `edad_60_mas`, `edad_sin_informacion`) |

### Cómo se cuenta

- **Ranking de médicos:** `COUNT` de filas de `fact_estudio` agrupadas por médico, sin
  unir el puente (unirlo contaría una vez por patología). Incluye reanálisis, que se
  informan aparte. Los estudios sin médico informado no entran en el ranking. A igual
  cantidad, ordena por número de médico.
- **Patologías por edad:** `fact_estudio` × `estudio_patologia` × `dim_patologia` ×
  `dim_paciente`, agrupado por código (sin distinguir mayúsculas, como el resto de los
  indicadores) y rango. Se usa `COUNT(DISTINCT fact_estudio.id)`: un estudio cuenta una
  vez por patología aunque el código figure escrito de dos formas.
- Cada estudio tiene un solo rango de edad, así que `total` (suma de los rangos de una
  patología) es la cantidad de estudios que pidieron esa patología. **Entre patologías
  no se suma**: un estudio con Fabry y Pompe aparece en las dos.
- Los estudios sin patologías (pedidos por genes) no aparecen en la pregunta 4 y sí en
  el ranking.

Ejemplo: un pedido con Fabry y Pompe y otro con Fabry son **dos estudios** en el
ranking, y en patologías dan Fabry 2 y Pompe 1.

### Gráficos

- Pregunta 2: barras horizontales, «Médico #ID · especialidad», el que más deriva arriba.
- Pregunta 4: barras agrupadas por patología, una barra por rango de edad con datos.
  Los colores son fijos por rango (ámbar para 0 a 17 años, azul para adultos, gris sin
  información), de modo que un filtro no los cambia.

## Verificación

Desde `back/`, en Git Bash:

```bash
./.venv/Scripts/python.exe -m pytest -q tests/test_etl_clinica.py tests/test_indicadores_demanda.py tests/test_warehouse.py
./.venv/Scripts/python.exe -m etl
```

El segundo comando reconstruye el warehouse configurado; no modifica la operativa.
No hace falta una migración Alembic para estas tablas: pertenecen a `WarehouseBase`.
La operativa debe tener previamente las migraciones de `develop`.

El resumen incluye `dim_paciente`, `dim_medico`, `dim_patologia` y las facts ya
disponibles. En SQLite se puede verificar:

```sql
SELECT rango_edad, provincia FROM dim_paciente ORDER BY orden_edad;
SELECT etiqueta, especialidad FROM dim_medico ORDER BY id;
SELECT codigo, nombre FROM dim_patologia ORDER BY codigo;
SELECT status, detail FROM etl_runs ORDER BY id DESC LIMIT 1;
PRAGMA foreign_key_check;
```

Las pruebas cubren límites de edad, cumpleaños, hora argentina, datos faltantes,
varias patologías, proyección de staging, repetibilidad y conservación del archivo
operativo. Las de indicadores verifican permisos, filtros por fecha y provincia, que
no haya conteos duplicados, los topes y que los totales coincidan con la operativa.

## Límites

- La ficha del paciente no tiene provincia de residencia: los perfiles quedan como
  «Sin información» y el filtro de provincia usa el centro del turno.
- Los médicos se muestran seudonimizados («Médico #ID»): el warehouse no guarda nombres.
- Como en la base del ETL, una recarga fallida puede dejar el warehouse incompleto.
  `etl_runs` registra el error; debe corregirse y repetirse antes de usar indicadores.
- No existe historial demográfico inmutable: corregir la fecha de nacimiento en la
  operativa puede cambiar las edades históricas calculadas en una recarga posterior.
- Las nuevas dimensiones no convierten el archivo completo en un dataset público:
  staging y las referencias al origen siguen requiriendo acceso restringido.
