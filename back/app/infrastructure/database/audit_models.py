"""Tabla `audit_log` y los listeners que la llenan solos al guardar (decisión 021).

Los repositorios escriben de dos maneras y las dos quedan registradas en la misma transacción (un rollback
del pedido también deshace el registro):
- ORM (`session.add`, cambios de atributos, `session.delete`): `after_flush`.
- Sentencias `update`/`delete`/`insert ... returning` sobre la tabla: `do_orm_execute`.
"""
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import JSON, Delete, Index, Insert, Integer, String, Update, event, insert, select
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, attributes, mapped_column

from app.domain.entities.audit import AUDITED_TABLES, SYSTEM_ACTOR, auditable_changes
from app.infrastructure.database.logistics_models import UTCDateTime
from app.infrastructure.database.session import Base

# session.info[ACTOR_KEY] = (id, nombre) del usuario del pedido; lo carga `audited_roles` al autenticar.
ACTOR_KEY = "audit_actor"
# Motivo del cambio, por sentencia: `.execution_options(audit_reason="...")`.
REASON_OPTION = "audit_reason"
CREATE, UPDATE, DELETE = "create", "update", "delete"


class AuditLogModel(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id"),
                      Index("ix_audit_log_parent", "parent_entity", "parent_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime)
    entity: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[int] = mapped_column(Integer)
    parent_entity: Mapped[str | None] = mapped_column(String(60), nullable=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(10))
    changes: Mapped[dict] = mapped_column(JSON)
    # Sin clave foránea a users: el registro tiene que sobrevivir aunque se borre el usuario.
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_name: Mapped[str] = mapped_column(String(210))
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


def _plain(value):
    """Valor guardable en JSON."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return (value.astimezone(UTC) if value.tzinfo else value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _entry(session: Session, table: str, row: dict, action: str, changes: dict, reason: str | None = None) -> dict:
    parent = AUDITED_TABLES[table]
    actor_id, actor_name = session.info.get(ACTOR_KEY, (None, SYSTEM_ACTOR))
    return {"at": datetime.now(UTC), "entity": table, "entity_id": row["id"],
            "parent_entity": parent[0] if parent else None, "parent_id": row.get(parent[1]) if parent else None,
            "action": action, "actor_id": actor_id, "actor_name": actor_name, "reason": reason,
            "changes": auditable_changes({field: [_plain(old), _plain(new)] for field, (old, new) in changes.items()})}


def _write(session: Session, entries: list[dict]) -> None:
    # Por la conexión y no por la sesión: no vuelve a pasar por los listeners ni ensucia la sesión.
    if entries:
        session.connection().execute(insert(AuditLogModel.__table__), entries)


def _audited_table(instance) -> str | None:
    name = getattr(instance.__class__, "__tablename__", None)
    return name if name in AUDITED_TABLES else None


def _columns(instance) -> dict:
    # Lee lo cargado en la sesión: un atributo expirado o con server_default saldría como None. Hoy no pasa
    # (expire_on_commit=False y las tablas auditadas no usan server_default); el id se lee aparte, cargándolo si hace falta.
    state = attributes.instance_state(instance)
    row = {attr.columns[0].name: state.dict.get(attr.key) for attr in state.mapper.column_attrs}
    row["id"] = state.mapper.primary_key_from_instance(instance)[0]
    return row


@event.listens_for(Session, "after_flush")
def _audit_flush(session: Session, _context) -> None:
    entries = []
    for instance in session.new:
        if table := _audited_table(instance):
            row = _columns(instance)
            entries.append(_entry(session, table, row, CREATE, {k: (None, v) for k, v in row.items()}))
    for instance in session.dirty:
        if table := _audited_table(instance):
            state = attributes.instance_state(instance)
            changes = {}
            for attr in state.mapper.column_attrs:
                history = state.attrs[attr.key].history
                if history.added or history.deleted:
                    changes[attr.columns[0].name] = (history.deleted[0] if history.deleted else None,
                                                     history.added[0] if history.added else None)
            if changes:
                entries.append(_entry(session, table, _columns(instance), UPDATE, changes))
    for instance in session.deleted:
        if table := _audited_table(instance):
            row = _columns(instance)
            entries.append(_entry(session, table, row, DELETE, {k: (v, None) for k, v in row.items()}))
    _write(session, entries)


def _rows(session: Session, table, where) -> list[dict]:
    query = select(table) if where is None else select(table).where(where)
    return [dict(row) for row in session.execute(query).mappings()]


@event.listens_for(Session, "do_orm_execute")
def _audit_statement(state: ORMExecuteState):
    statement = state.statement
    if not isinstance(statement, (Insert, Update, Delete)) or statement.table.name not in AUDITED_TABLES:
        return None
    # La tabla del metadata y no `statement.table`: esa viene anotada con el modelo y un select la devolvería
    # como objetos ORM (de la sesión, quizá desactualizados) en vez de filas.
    session, table = state.session, Base.metadata.tables[statement.table.name]
    reason = state.execution_options.get(REASON_OPTION)
    if isinstance(statement, Insert):
        # Sin RETURNING no hay forma segura de saber qué filas entraron: se exige en vez de perder el registro.
        names = [column["name"] for column in statement.returning_column_descriptions]
        if "id" not in names:
            raise RuntimeError(f"Un INSERT en {table.name} (auditada) necesita .returning({table.name}.c.id).")
        frozen = state.invoke_statement().freeze()
        ids = [row[names.index("id")] for row in frozen().all()]
        if ids:
            _write(session, [_entry(session, table.name, row, CREATE, {k: (None, v) for k, v in row.items()}, reason)
                             for row in _rows(session, table, table.c.id.in_(ids))])
        return frozen()
    before = _rows(session, table, statement.whereclause)
    result = state.invoke_statement()
    if result.rowcount == 0:
        return result
    # pysqlite abre la transacción con la primera escritura: si esta sentencia es la primera del pedido, `before`
    # se leyó sin lock y otro pedido pudo cambiar filas en el medio. Si no coinciden las cuentas, se aborta el
    # pedido en vez de perder el registro (queda en la decisión 021). Con la misma cuenta, el valor anterior
    # podría ser el de antes del otro pedido: riesgo aceptado mientras la base sea SQLite.
    if result.rowcount != len(before):
        raise RuntimeError(f"Cambiaron filas de {table.name} mientras se auditaba; se deshace el pedido.")
    if isinstance(statement, Delete):
        _write(session, [_entry(session, table.name, row, DELETE, {k: (v, None) for k, v in row.items()}, reason)
                         for row in before])
        return result
    after = {row["id"]: row for row in _rows(session, table, table.c.id.in_([row["id"] for row in before]))}
    entries = []
    for old in before:
        new = after.get(old["id"], {})
        changes = {k: (old[k], new.get(k)) for k in old if old[k] != new.get(k)}
        if changes:
            entries.append(_entry(session, table.name, new, UPDATE, changes, reason))
    _write(session, entries)
    return result
