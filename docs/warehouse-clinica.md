# Dimensiones clínicas del warehouse

## Alcance

Dimensiones compartidas para los indicadores de derivaciones por médico y demanda
por patología y rango de edad. El ETL las carga desde la operativa sin consultar APIs
externas. Su cargador está en `back/etl/dimensions_clinica.py` y se ejecuta desde
`correr_etl`.

Esta etapa no incorpora `fact_estudio`, endpoints ni paneles de demanda. La fact de
estudios y su relación multivaluada con patologías deben integrarse antes de publicar
esos indicadores. El molde y los filtros comunes ya están disponibles en
`Indicadores.jsx`, `Panel.jsx`, `useIndicador.js` y `get_filtros`.

La base común incluye `fact_estado` para tiempos por etapa; esa tabla no reemplaza la
fact de estudios utilizada para contar demanda.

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
El filtro común disponible usa la provincia del centro (`dim_centro`), una dimensión
geográfica diferente que no puede presentarse como residencia. Al integrar la fact
compartida debe definirse su relación con el centro, incluidos estudios sin turno o
con varios turnos. No se debe ignorar el filtro de provincia ni unir centros sin esa
relación, porque produciría conteos incorrectos.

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

## Contrato para conectar las facts

`cargar_dimensiones_clinicas(session, estudios=None)` carga las dimensiones **una sola
vez por recarga**, y devuelve:

```python
dict[int, ContextoEstudio]  # clave: studies.id en la operativa

@dataclass(frozen=True)
class ContextoEstudio:
    fecha_id: int
    paciente_id: int         # perfil en dim_paciente, NO patients.id
    medico_id: int           # dim_medico.id, NO users.id
    patologia_ids: tuple[int, ...]  # IDs únicos de dim_patologia
```

Actualmente `correr_etl` invoca la carga y registra sus conteos. Cuando se incorpore el
cargador de estudios, conservar su retorno en esa misma llamada y pasárselo:

```python
# Esquema de integración futura; cargar_fact_estudio todavía no está implementado.
contextos = cargar_dimensiones_clinicas(session, estudios)
filas_estudios = cargar_fact_estudio(session, estudios, contextos)
```

No llamar al cargador de dimensiones otra vez por cada fact. Todas deben usar las
claves de la misma recarga. No reutilizar IDs sustitutos guardados en corridas previas.
`leer_estudios_clinicos(session)` permite reutilizar la lectura mínima del staging.
La dimensión fecha incluye las fechas de estas solicitudes, incluso anteriores a 2025.

### Varios códigos en un estudio

La fact de estudios debe mantener **una fila por estudio**. Para asociar todas sus
patologías se requiere una tabla puente con pares únicos `(estudio, patologia)`.
`ContextoEstudio.patologia_ids` proporciona ese conjunto. Esa tabla puente se incorporará
con `fact_estudio`, no está creada en esta etapa.

- Ranking de médicos: contar estudios de la fact, sin unir patologías.
- Demanda por patología/edad: unir la fact, perfil demográfico y puente; cada estudio
  aporta una unidad a cada patología solicitada.
- Total general tras unir el puente: `COUNT(DISTINCT estudio_id)`. No sumar las barras
  por patología como si fueran categorías excluyentes.
- Estudios sin patologías: siguen en el total y el ranking. El futuro panel debe
  distinguirlos de los pedidos por una patología concreta.
- Los reanálisis son solicitudes distintas cuando tienen otro `studies.id`. Un filtro
  para excluirlos requerirá llevar `original_study_id` a la fact.

Ejemplo: un pedido con Fabry y Pompe y otro con Fabry son **dos estudios**, aunque la
distribución por patología sume tres asociaciones: Fabry 2, Pompe 1.

## Verificación

Desde `back/`, en Git Bash:

```bash
./.venv/Scripts/python.exe -m pytest -q tests/test_etl_clinica.py tests/test_warehouse.py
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
operativo. Los endpoints existentes de logística y sus permisos también se verifican.

## Límites de esta etapa

- Aún no hay gráficos ni endpoints para las preguntas de demanda: faltan la fact de
  estudios y su puente. Los filtros y el molde comunes ya están incorporados.
- Como en la base del ETL, una recarga fallida puede dejar el warehouse incompleto.
  `etl_runs` registra el error; debe corregirse y repetirse antes de usar indicadores.
- No existe historial demográfico inmutable: corregir la fecha de nacimiento en la
  operativa puede cambiar las edades históricas calculadas en una recarga posterior.
- Las nuevas dimensiones no convierten el archivo completo en un dataset público:
  staging y las referencias al origen siguen requiriendo acceso restringido.
