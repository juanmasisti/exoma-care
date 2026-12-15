# Registro de auditoría de logística

Fecha: 24/11/2026. Área de logística (Ivo). La visibilidad por rol es una **propuesta a confirmar con
el profesor**.

## Qué se hizo

- Tabla genérica `audit_log` (migración `0022`; nació como `0020` y se renumeró al integrar develop,
  donde la `0020` y la `0021` ya eran de catálogo y pagos): entidad (nombre de la tabla) e id, padre opcional,
  acción (`create`, `update`, `delete`), campos con valor anterior y nuevo (`changes`, JSON
  `{campo: [anterior, nuevo]}`), quién (`actor_id`, `actor_name`), cuándo (`at`, UTC) y por qué
  (`reason`). Sin clave foránea a `users`: el registro sobrevive aunque se borre el usuario.
- Se llena sola para una **lista explícita** de tablas (`AUDITED_TABLES` en
  `back/app/domain/entities/audit.py`): turnos, avisos de extracción, muestras, órdenes del día,
  paradas, retiros, lotes y sus ítems.
- `GET /api/audit/{entity}/{entity_id}` para consultar el historial, con permisos por rol.
- Línea de tiempo en el front (`front/src/features/logistica/historial/`) en Día de extracción, detalle
  del lote, Órdenes del día y la app del transportista. Seguimiento usa el mismo componente con
  `stage_dates`, sin pedir el historial.
- Seguimiento: `stage_dates` en el tracking, con la fecha en que la muestra vigente llegó a cada etapa.
- Contrato en [logística](../logistica.md#registro-de-auditoría).

## Qué se decidió

- **Automático, con listeners de SQLAlchemy** (`back/app/infrastructure/database/audit_models.py`), para
  no depender de que cada caso de uso se acuerde. Los repositorios escriben de dos maneras y las dos
  quedan: el ORM (`session.add`, cambios de atributos, `session.delete`) por `after_flush`, y las
  sentencias `update`/`delete`/`insert` condicionales por `do_orm_execute`. El registro se escribe en la
  misma transacción: si el pedido hace rollback, el historial también.
- **Sumarse es agregar una línea** a `AUDITED_TABLES` (por nombre de tabla, para no importar modelos de
  otras áreas). El mecanismo no se toca. Con el padre (`sample_set_items → sample_sets`,
  `route_stops → daily_routes`, `route_pickups → route_stops`) el historial de un lote u orden muestra
  también sus hijas directas. Los retiros cuelgan de la parada, no de la orden: en la orden se ven las
  paradas retiradas; cada muestra retirada se ve en el historial de la muestra.
- **Un INSERT por sentencia en una tabla auditada tiene que traer `RETURNING id`**: es la única forma
  segura de saber qué fila entró. Sin eso el listener lanza error en vez de perder el registro. Se
  cambiaron `add_route` y `add_item` (que usaban `rowcount`); `open_set` ya lo tenía.
- **Quién: en `session.info`, no en un contextvar.** FastAPI corre las dependencias sync en el
  threadpool con una copia del contexto: un contextvar cargado al autenticar no llega al endpoint. La
  sesión es la misma en todo el pedido y es la transacción. Lo carga `audited_roles` en
  `back/app/api/logistics_dependencies.py` (envuelve `require_roles`; no se tocó `get_current_user`).
  Sin usuario (webhook del bot, simulador del bot, `consultar_retiros`, seeders) queda **"Sistema"**. El
  simulador queda sin usuario a propósito: simula al bot. El armado automático del lote corre en el
  pedido de la llegada y queda a nombre de quien la registró.
- **Por qué**: `execution_options(audit_reason=...)` en la sentencia. Hoy solo el remuestreo
  (`SampleRepository.discard` recibe el motivo).
- **Datos sensibles**: nunca se guardan columnas cuyo nombre tenga como palabra `password`, `token`,
  `secret` o `api_key` (`SENSITIVE_COLUMN`). Por palabra y no por subcadena, para no tapar columnas
  legítimas como `idempotency_key`. Mira nombres de columna; lo que viaja dentro de un JSON no se
  filtra. Hoy ninguna tabla auditada tiene esas columnas y el secreto del webhook va en un header, no
  en el aviso.
- **`sample_events` se mantiene.** Es historia de dominio: guarda la hora real de la extracción (la del
  bot, no la de llegada del aviso), el motivo del remuestreo y alimenta el seguimiento, el historial
  de descartadas y `stage_dates`. `audit_log` es el registro transversal de quién cambió qué.
  Reemplazarlo obligaba a migrar datos y a sacar la hora de extracción de un JSON. Queda como posible
  unificación futura.
- **Visibilidad en un solo lugar** (`AUDIT_VISIBILITY` en `audit.py`). PROPUESTA:
  - Paciente: turnos y muestras de **sus** estudios, solo cambios de estado con fecha, sin quién ni
    otros campos. La muestra se le muestra por etapas del seguimiento (`received` e `in_sample_set`
    son la misma; descartada = remuestreo), no por estado interno, y sin el motivo.
  - Administrativo (y transportista mientras sea el mismo rol, decisión 016): todo lo de logística.
  - super_admin: todo lo auditado.
  - Resto: 403 (primero se mira el rol). Sin sesión: 401. Tabla no auditada o id inexistente: 404.
    Turno o muestra de otro paciente: 404, igual que uno inexistente.
- La respuesta se valida con el modelo de la vista del rol, no por la forma de cada entrada.
- Órdenes del día y transportista muestran el historial plegado: se pide recién al abrirlo, para no
  hacer un pedido por orden.

## Qué quedó pendiente

- Confirmar con el profesor la visibilidad por rol (sobre todo qué ve el paciente y el transportista
  cuando exista su rol).
- Carrera aceptada mientras la base sea SQLite: pysqlite abre la transacción con la primera escritura.
  Si una UPDATE auditada es la primera del pedido, la lectura previa va sin lock. Si otro pedido cambió
  filas en el medio y las cuentas no coinciden, se aborta el pedido (no se pierde el registro); con la
  misma cuenta, el valor "anterior" podría ser el de antes del otro pedido. Con Postgres y
  `UPDATE ... RETURNING` se cierra.
- Los atributos se leen de la sesión: un atributo expirado o con `server_default` saldría como `None`.
  Hoy no pasa (`expire_on_commit=False`, sin `server_default` en las tablas auditadas).
- `studies` ya se audita (14/12/2026, Tomás, para los tiempos por etapa del data warehouse). Lo ve
  el super admin; el administrativo sigue viendo solo logística. Falta, si se quiere, sumar a
  Seguimiento las fechas de "Datos recibidos", "En análisis" y "Resultado disponible".
- Avisar a Juanma (`reconcile_legacy_family_revision.py`: `0022` y `audit_log`) y al dueño de
  `reconcile_legacy_bioinformatics_revision.py` (`audit_log` excluida como las tablas de la 0018).
- Los campos se muestran al personal con su nombre técnico (`picked_up_at: — → ...`). Si el
  administrativo lo pide, se agregan textos por campo.
