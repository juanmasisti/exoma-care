# Data warehouse: base y primer indicador

Fecha: 10/12/2026. Base del warehouse (Ivo), para que cada área sume sus hechos y paneles. Ver
[warehouse](../warehouse.md).

## Qué se hizo

- `warehouse.db`, una base SQLite aparte, con `etl_runs`, `dim_fecha`, `dim_centro` y `fact_muestra`.
- ETL en `back/etl/` (`python -m etl`): extract en solo lectura, staging, dimensiones y la fact de muestras.
- Endpoints `GET /api/indicadores/estado` y `GET /api/indicadores/remuestreo-por-centro`, solo para gerente
  médico y super admin.
- Pantalla **Indicadores** con el gráfico de remuestreo por centro (Recharts) y el ítem en el menú.

## Qué se decidió

- **SQLite aparte, con Base propia y sin Alembic.** `WarehouseBase` no es la `Base` de la operativa, así
  que Alembic no ve estas tablas. Si el ETL o un reporte falla, la app sigue andando.
- **Recarga completa e idempotente.** En cada corrida se tiran y se recrean todas las tablas menos
  `etl_runs`; así una columna nueva en `models.py` aparece sola. Correrlo dos veces da lo mismo. Como SQLite
  confirma los `DROP` y `CREATE`, si una corrida falla a mitad el warehouse queda incompleto hasta la
  siguiente; `etl_runs` registra el error.
- **Origen en solo lectura** (`mode=ro&uri=true`): SQLite rechaza cualquier escritura del ETL en la operativa.
- **Staging genérico por `reflect`**: copia tal cual las tablas listadas en `TABLAS` a `stg_*`, sin claves
  foráneas.
- **`dim_fecha` como rango de días** (del 1/1/2025 a un año adelante) con clave AAAAMMDD (`fecha_id`, en el
  dominio). Las fechas se pasan de UTC a hora argentina antes de asignar el día.
- **Sin datos personales** en dims ni facts: lo verifica `test_el_warehouse_no_tiene_datos_personales`.
- El porcentaje de remuestreo se calcula en el caso de uso (regla de negocio), no en SQL.

## Qué quedó pendiente

- Filtros (desde, hasta, provincia), tarjetas y molde de paneles del front.
- Hechos de turnos, lotes y estados de logística, y los de las otras áreas.
- Datos DEMO para que los gráficos tengan variedad.
- Botón "Actualizar datos" para el super admin (hoy el ETL se corre a mano).
