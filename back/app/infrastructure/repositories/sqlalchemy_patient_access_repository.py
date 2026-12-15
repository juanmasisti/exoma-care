"""Permisos que el paciente da a otros médicos para ver y editar su historia clínica."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.entities.roles import UserRole
from app.infrastructure.database.models import Paciente, Usuario
from app.infrastructure.database.patient_clinical_models import PatientPhysicianAccess


class SQLAlchemyPatientAccessRepository:
    def __init__(self, session: Session):
        self.session = session

    def patient_for_user(self, user_id: int) -> dict | None:
        row = self.session.execute(
            select(Paciente.id, Paciente.created_by_physician_id).where(Paciente.usuario_id == user_id)
        ).first()
        return {"id": row.id, "created_by_physician_id": row.created_by_physician_id} if row else None

    def physicians(self) -> list[dict]:
        rows = self.session.scalars(
            select(Usuario).where(Usuario.role == UserRole.TREATING_PHYSICIAN)
            .order_by(Usuario.last_name, Usuario.first_name, Usuario.id)
        )
        return [{"id": user.id, "name": f"{user.first_name} {user.last_name}".strip(),
                 "specialty": user.specialty, "license_number": user.license_number} for user in rows]

    def is_physician(self, user_id: int) -> bool:
        return self.session.scalar(
            select(Usuario.id).where(Usuario.id == user_id, Usuario.role == UserRole.TREATING_PHYSICIAN)
        ) is not None

    def granted_ids(self, patient_id: int) -> set[int]:
        return set(self.session.scalars(
            select(PatientPhysicianAccess.physician_id).where(PatientPhysicianAccess.patient_id == patient_id)
        ))

    def grant(self, patient_id: int, physician_id: int, now: datetime) -> None:
        """Idempotente: si ya tenía acceso no cambia nada (tampoco la fecha original)."""
        if self.session.get(PatientPhysicianAccess, (patient_id, physician_id)) is not None:
            return
        self.session.add(PatientPhysicianAccess(patient_id=patient_id, physician_id=physician_id, granted_at=now))
        try:
            self.session.commit()
        except IntegrityError:  # dos pedidos a la vez: ganó el otro, el resultado es el mismo
            self.session.rollback()

    def revoke(self, patient_id: int, physician_id: int) -> None:
        self.session.execute(delete(PatientPhysicianAccess).where(
            PatientPhysicianAccess.patient_id == patient_id, PatientPhysicianAccess.physician_id == physician_id))
        self.session.commit()
