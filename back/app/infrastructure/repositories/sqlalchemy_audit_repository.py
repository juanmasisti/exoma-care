from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.domain.entities.logistics import TIMEZONE
from app.infrastructure.database.audit_models import AuditLogModel
from app.infrastructure.database.models import Paciente
from app.infrastructure.database.session import Base
from app.infrastructure.database.study_models import StudyModel


class SQLAlchemyAuditRepository:
    def __init__(self, session: Session):
        self.session = session

    def exists(self, entity: str, entity_id: int) -> bool:
        table = Base.metadata.tables[entity]
        return self.session.scalar(select(table.c.id).where(table.c.id == entity_id)) is not None

    def owner_user_id(self, entity: str, entity_id: int) -> int | None:
        # PROVISORIO, como en turnos (decisión 005): lectura directa de studies y patients para saber de quién es
        # el turno o la muestra (las dos tablas tienen study_id). Solo lectura.
        table = Base.metadata.tables[entity]
        return self.session.scalar(
            select(Paciente.usuario_id).join(StudyModel, StudyModel.patient_id == Paciente.id)
            .join(table, table.c.study_id == StudyModel.id).where(table.c.id == entity_id))

    def history(self, entity: str, entity_id: int) -> list[dict]:
        # La entidad y sus hijas directas (ítems de un lote, paradas de una orden del día).
        own = and_(AuditLogModel.entity == entity, AuditLogModel.entity_id == entity_id)
        children = and_(AuditLogModel.parent_entity == entity, AuditLogModel.parent_id == entity_id)
        entries = self.session.scalars(select(AuditLogModel).where(or_(own, children))
                                       .order_by(AuditLogModel.at, AuditLogModel.id)).all()
        # En hora de Argentina, como el resto de las respuestas de logística.
        return [{"id": entry.id, "at": entry.at.astimezone(TIMEZONE), "entity": entry.entity,
                 "entity_id": entry.entity_id, "action": entry.action, "changes": entry.changes,
                 "actor_name": entry.actor_name, "reason": entry.reason} for entry in entries]
