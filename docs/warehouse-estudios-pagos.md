# Warehouse: estudios y pagos

Área de Tomás (estudios, presupuesto, pagos, cupones, obras sociales y reanálisis). Responde las
preguntas 1, 3, 6, 12 a 18 y 21 del plan del data warehouse. Usa las dimensiones clínicas de Juanma
([warehouse-clinica](warehouse-clinica.md)) y la base de Ivo ([warehouse](warehouse.md)).

## Piezas

| Pieza | Dónde |
|---|---|
| Etapas del embudo y medios de pago (reglas) | `back/app/domain/entities/indicators_estudios.py` |
| `dim_obra_social`, `dim_medio_pago`, `fact_estudio`, `estudio_patologia`, `fact_pago` | `back/app/infrastructure/warehouse/models.py` (al final) |
| Dimensiones de obra social y medio de pago | `back/etl/dimensions_pagos.py` |
| `fact_estudio`, puente con patologías y `fact_estado` de estudios | `back/etl/facts_estudios.py` |
| `fact_pago` | `back/etl/facts_pagos.py` |
| Consultas, servicio y rutas | `infrastructure/warehouse/repository_estudios.py`, `use_cases/indicators_estudios.py`, `api/routes/indicators_estudios.py` |
| Paneles | `front/src/features/indicadores/paneles/` (lista en `estudiosPagos.js`) |
| Seeder DEMO | `back/seeders/indicadores_estudios.py` (`python -m seeders indicadores`) |

Las consultas y el servicio son "mezclas" (`EstudiosPagosQueries`, `EstudiosPagosIndicadores`) que
heredan `SQLAlchemyIndicatorsRepository` e `IndicatorsService`, y las rutas van en su propio router: así
casi no se tocan archivos compartidos.

## Diccionario

**`dim_obra_social`**: una fila por obra social presupuestada (`obra_social_origen_id` es el id de la API
de obras sociales) más **Particular** (sin obra social, `obra_social_origen_id` nulo).

**`dim_medio_pago`**: `efectivo`, `mercadopago`, `sin_cargo` (cupón o cobertura que dejan en cero la parte
del paciente), `obra_social` (la obra social cubre el 100 %: no hay pago del paciente) y `simulado`
(pagos anteriores a Mercado Pago, sin medio). Están todos aunque no se usen.

**`fact_estudio`**: una fila por estudio.

| Columna | Qué es |
|---|---|
| `fecha_id` | Día de la solicitud (hora argentina) |
| `paciente_id`, `medico_id` | Perfil de edad y médico solicitante (dimensiones de Juanma) |
| `centro_id` | Centro del último turno: da la **provincia** del estudio. Nulo si no sacó turno |
| `obra_social_id` | Con qué se presupuestó (Particular u obra social). Nulo sin presupuesto |
| `estado_actual`, `etapa_maxima` | Estado del estudio y etapa del embudo a la que llegó (1 a 7) |
| `es_reanalisis`, `es_pompe` | Reanálisis (EC-14); pidió Pompe |
| `presupuesto_usd_cents`, `descuento_reanalisis_usd_cents` | Total presupuestado y descuento del 30 % |
| `cobertura_estado`, `horas_autorizacion` | `sin_cobertura`, `pendiente`, `autorizada` o `rechazada`; horas del pedido a la respuesta |
| `horas_solicitud_a_presupuesto`, `horas_presupuesto_a_pago` | Tiempos del área de estudios |
| `dias_punta_a_punta` | Solicitud → `resultado_disponible` (del historial). Nulo sin resultado |

**`estudio_patologia`**: puente estudio ↔ patología (un estudio puede pedir varias). Las preguntas por
patología cuentan el estudio en cada una.

**`fact_pago`**: una fila por estudio pagado o cubierto. Fecha: el cobro al paciente o, si la obra social
cubre todo, la autorización. Montos en centavos: `total_usd_cents` (presupuesto),
`obra_social_usd_cents`, `paciente_usd_cents` (ya con el cupón), `descuento_cupon_usd_cents`,
`paciente_ars_cents` (de la cotización del pago; nulo en pagos anteriores). `cuotas`: las del pago
aprobado de Mercado Pago, 1 en efectivo, nulo si no pagó el paciente. `medico_cupon_id`: médico que
repartió el cupón. `factura_estado`: `emitida`, `error`, `pendiente` o `sin_factura`.

**`fact_estado`** (modelo de Ivo): se suman las filas `entidad = "estudio"` de los estados `creado`,
`pendiente_pago`, `pendiente_autorizacion`, `pagado` y `autorizado`, con las horas en cada uno. Salen de
`audit_log`, que desde ahora registra `studies`.

## Endpoints

Todos `GET`, para gerente médico y super admin, con `?desde=&hasta=&provincia=`. Devuelven filas listas
para el gráfico.

| Ruta | Pregunta | Fecha que filtra |
|---|---|---|
| `/api/indicadores/estudios-por-mes`, `/estudios-por-patologia` | 1 | Solicitud |
| `/api/indicadores/embudo-estudios` | 3 (sin reanálisis) | Solicitud |
| `/api/indicadores/duracion-por-mes` | 6 | Solicitud |
| `/api/indicadores/ingresos-por-mes` | 12 (dólares y pesos) | Pago |
| `/api/indicadores/obras-sociales` | 13 | Pago |
| `/api/indicadores/cobertura-por-obra-social` | 14 | Pago |
| `/api/indicadores/coberturas` | 15 | Solicitud |
| `/api/indicadores/medios-de-pago`, `/cuotas` | 16 | Pago |
| `/api/indicadores/cupones-por-medico` | 17 | Pago |
| `/api/indicadores/ingresos-por-patologia` | 18 | Pago |
| `/api/indicadores/reanalisis-por-patologia` | 21 | Solicitud |

`/api/indicadores/resumen` suma `estudios`, `dias_punta_a_punta`, `ingresos_usd_cents` e
`ingresos_ars_cents` (tarjetas).

## Decisiones

- **Provincia por el turno.** El paciente no tiene provincia cargada; la del estudio sale del centro de
  su último turno. Al filtrar por provincia quedan fuera los estudios sin turno.
- **Embudo sin reanálisis**: no pasan por turno, extracción ni envío.
- **Ingresos = paciente + obra social**, en dólares. Los pesos son solo lo cobrado al paciente, a la
  cotización de cada pago, en su propio gráfico (pesos y dólares no comparten eje).
- **Códigos de patología sin distinguir mayúsculas** en los gráficos (el catálogo DEMO usa `fabry` y las
  solicitudes `FABRY`), como la regla de Pompe urgente.
- **Staging con columnas explícitas**: no se copian las URLs de autorización de la obra social, los
  links de pago, el CAE ni los códigos de cupón.
- **Seeder por la conexión y no por el ORM**: así el historial queda con las fechas del circuito y no con
  la de hoy. No crea muestras (es de logística).
