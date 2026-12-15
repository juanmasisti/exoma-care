"""Acceso del médico a la ficha de un paciente: el creador, los médicos que el paciente autorizó y, en
pacientes sin creador registrado, todos. Sin acceso se responde 404, como si no existiera."""
from fastapi import Depends, HTTPException
from pydantic import PositiveInt
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.api.dependencies import get_database_session
from app.domain.entities.roles import UserRole
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.repositories.sqlalchemy_patient_repository import SQLAlchemyPatientRepository

NO_PATIENT_ACCESS = "El paciente no existe o no está disponible para tu perfil."
physician = require_roles(UserRole.TREATING_PHYSICIAN)


def ensure_patient_access(session: Session, patient_id: int, actor: AuthenticatedUser) -> None:
    """Solo restringe al médico tratante; otros roles mantienen sus propias reglas."""
    if actor.role is UserRole.TREATING_PHYSICIAN and not SQLAlchemyPatientRepository(session).physician_can_access(
            patient_id, actor.id):
        raise HTTPException(404, detail=NO_PATIENT_ACCESS)


def patient_access(patient_id: PositiveInt, actor: AuthenticatedUser = Depends(physician),
                   session: Session = Depends(get_database_session)) -> AuthenticatedUser:
    ensure_patient_access(session, patient_id, actor)
    return actor
