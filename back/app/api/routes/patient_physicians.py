"""Portal del paciente: médicos de la institución con acceso a su historia clínica."""
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, PositiveInt
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session
from app.api.logistics_dependencies import patient
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.repositories.sqlalchemy_patient_access_repository import SQLAlchemyPatientAccessRepository
from app.use_cases.patient_access import PatientAccessConflict, PatientAccessNotFound, PatientAccessService

router = APIRouter(prefix="/api/paciente/medicos", tags=["acceso de médicos a la historia clínica"])


def get_service(session: Session = Depends(get_database_session)) -> PatientAccessService:
    return PatientAccessService(SQLAlchemyPatientAccessRepository(session))


class PhysicianAccessResponse(BaseModel):
    id: int
    name: str
    specialty: str | None
    license_number: str | None
    access: Literal["creator", "granted", "none", "open"]


def http_error(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, PatientAccessNotFound) else 409, detail=str(exc))


@router.get("", response_model=list[PhysicianAccessResponse])
def list_physicians(user: AuthenticatedUser = Depends(patient), service: PatientAccessService = Depends(get_service)):
    try:
        return service.list(user.id)
    except PatientAccessNotFound as exc:
        raise http_error(exc) from exc


@router.put("/{physician_id}", status_code=204)
def grant_access(physician_id: PositiveInt, user: AuthenticatedUser = Depends(patient),
                 service: PatientAccessService = Depends(get_service)):
    try:
        service.grant(user.id, physician_id, datetime.now(UTC))
    except PatientAccessNotFound as exc:
        raise http_error(exc) from exc
    return Response(status_code=204)


@router.delete("/{physician_id}", status_code=204)
def revoke_access(physician_id: PositiveInt, user: AuthenticatedUser = Depends(patient),
                  service: PatientAccessService = Depends(get_service)):
    try:
        service.revoke(user.id, physician_id)
    except (PatientAccessNotFound, PatientAccessConflict) as exc:
        raise http_error(exc) from exc
    return Response(status_code=204)
