"""Auditoría de estudios: cada cambio de estado queda en audit_log con su fecha (tiempos del warehouse)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.audit_models import AuditLogModel
from appointments_setup import ADMIN, PAID, client, login  # noqa: F401
from test_audit_api import SUPER_ADMIN, audit, history  # noqa: F401
from test_extraction_api import extraction  # noqa: F401


def study_entries(engine, study_id):
    with Session(engine) as session:
        return session.scalars(select(AuditLogModel).where(AuditLogModel.entity == "studies",
                                                           AuditLogModel.entity_id == study_id)
                               .order_by(AuditLogModel.id)).all()


def test_a_status_change_of_a_study_is_recorded_with_its_date(audit):
    _http, engine, _appointment_id, _sample_id = audit
    # Reservar el turno pasa el estudio de "pagado" a "turno_sacado".
    changes = [entry.changes["status"] for entry in study_entries(engine, PAID) if "status" in entry.changes]
    assert ["pagado", "turno_sacado"] in changes
    assert all(entry.at is not None and entry.parent_entity is None for entry in study_entries(engine, PAID))


def test_the_super_admin_sees_the_history_of_a_study_and_the_lab_administrator_does_not(audit):
    http, _engine, _appointment_id, _sample_id = audit
    response = history(http, "studies", PAID, SUPER_ADMIN)
    assert response.status_code == 200
    assert any(entry["changes"].get("status") == ["pagado", "turno_sacado"] for entry in response.json())
    # El administrativo sigue viendo solo el historial de logística.
    assert history(http, "studies", PAID, ADMIN).status_code == 403
