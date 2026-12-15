from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, PositiveInt, TypeAdapter
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import get_current_user
from app.api.dependencies import get_database_session
from app.domain.entities.audit import FULL, PATIENT_VIEW
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.repositories.sqlalchemy_audit_repository import SQLAlchemyAuditRepository
from app.use_cases.audit import AuditService, Forbidden, NotFound

router = APIRouter(prefix="/api", tags=["historial"])


def get_service(session: Session = Depends(get_database_session)) -> AuditService:
    return AuditService(SQLAlchemyAuditRepository(session))


class AuditEntryResponse(BaseModel):
    id: int
    at: datetime
    entity: str
    entity_id: int
    action: str
    changes: dict[str, list]
    actor_name: str
    reason: str | None


class PatientAuditEntryResponse(BaseModel):
    """Lo que ve el paciente: el cambio de estado y la fecha, sin quién ni otros valores."""
    at: datetime
    entity: str
    action: str
    from_status: str | None
    to_status: str | None


VIEW_ADAPTERS = {FULL: TypeAdapter(list[AuditEntryResponse]), PATIENT_VIEW: TypeAdapter(list[PatientAuditEntryResponse])}


@router.get("/audit/{entity}/{entity_id}",
            response_model=list[AuditEntryResponse] | list[PatientAuditEntryResponse])
def entity_history(entity: str, entity_id: PositiveInt, user: AuthenticatedUser = Depends(get_current_user),
                   service: AuditService = Depends(get_service)):
    try:
        view, entries = service.historial(entity, entity_id, user)
    except Forbidden as error:
        raise HTTPException(status_code=403, detail=str(error)) from None
    except NotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    # El modelo sale de la vista del rol, no de la forma de cada entrada: así la unión del response_model
    # (solo para la documentación) nunca elige la vista equivocada.
    return VIEW_ADAPTERS[view].validate_python(entries)
