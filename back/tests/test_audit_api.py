"""Consulta del historial (decisión 021): cada rol ve solo lo suyo."""
from datetime import datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.audit import PatientAuditEntryResponse
from app.domain.entities.logistics import TIMEZONE
from app.infrastructure.database.logistics_models import SampleModel
from app.infrastructure.database.models import Usuario
from app.infrastructure.repositories.sqlalchemy_sample_repository import SQLAlchemySampleRepository
from app.infrastructure.repositories.sqlalchemy_sample_set_repository import SQLAlchemySampleSetRepository
from appointments_setup import ADMIN, DOCTOR, OTHER_PATIENT, SOFIA, TEST_HASH, book, client, login  # noqa: F401
from test_extraction_api import extraction, notice  # noqa: F401

SUPER_ADMIN, BIOINFORMATICIAN = 6, 7
LATER = datetime(2026, 11, 3, 9, tzinfo=TIMEZONE)


@pytest.fixture
def audit(extraction):
    http, engine, _ = extraction
    with Session(engine) as session:
        session.add_all(Usuario(id=i, username=f"demo{i}", role=role, first_name="Demo", last_name="Prueba",
                                phone="000", email=f"demo{i}@example.test", password_hash=TEST_HASH)
                        for i, role in ((SUPER_ADMIN, "super_admin"), (BIOINFORMATICIAN, "bioinformatician")))
        session.commit()
    appointment_id = book(http).json()["id"]
    notice(http, "2.5")
    with Session(engine) as session:
        sample_id = session.scalar(select(SampleModel.id))
    return http, engine, appointment_id, sample_id


def history(http, entity, entity_id, user):
    return http.get(f"/api/audit/{entity}/{entity_id}", headers=login(http, user) if user else {})


def test_without_session_is_401(audit):
    http, _, appointment_id, _ = audit
    assert history(http, "appointments", appointment_id, None).status_code == 401


@pytest.mark.parametrize("user", [DOCTOR, BIOINFORMATICIAN])
def test_roles_without_a_view_are_403(audit, user):
    http, _, appointment_id, _ = audit
    response = history(http, "appointments", appointment_id, user)
    assert response.status_code == 403 and response.json()["detail"] == "Tu rol no permite ver este historial."
    # También ante una tabla que no se audita: primero se mira el rol.
    assert history(http, "users", 1, user).status_code == 403


def test_the_patient_sees_only_status_changes_with_their_date(audit):
    http, _, appointment_id, sample_id = audit
    response = history(http, "appointments", appointment_id, SOFIA)
    assert response.status_code == 200
    assert [(e["action"], e["from_status"], e["to_status"]) for e in response.json()] == [
        ("create", None, "booked"), ("update", "booked", "attended")]
    assert set(response.json()[0]) == {"at", "entity", "action", "from_status", "to_status"}
    assert response.json()[0]["at"].endswith("-03:00")
    samples = history(http, "samples", sample_id, SOFIA).json()
    assert [(e["from_status"], e["to_status"]) for e in samples] == [(None, "ready_for_pickup")]


def test_the_patient_sees_the_sample_by_stages_and_not_by_internal_status(audit):
    http, engine, _, sample_id = audit
    with Session(engine) as session:
        samples = SQLAlchemySampleRepository(session)
        for before, after in (("ready_for_pickup", "with_transporter"), ("with_transporter", "received"),
                              ("received", "in_sample_set")):
            samples.change_status([sample_id], before, after, LATER)
        session.commit()
    entries = history(http, "samples", sample_id, SOFIA).json()
    # received → in_sample_set queda en la misma etapa (central_lab): no aparece.
    assert [(e["from_status"], e["to_status"]) for e in entries] == [
        (None, "ready_for_pickup"), ("ready_for_pickup", "to_lab"), ("to_lab", "central_lab")]


def test_a_discarded_sample_is_the_resample_stage_for_the_patient(audit):
    http, engine, _, sample_id = audit
    with Session(engine) as session:
        assert SQLAlchemySampleRepository(session).discard(sample_id, "ready_for_pickup", "ADN insuficiente")
        session.commit()
    last = history(http, "samples", sample_id, SOFIA).json()[-1]
    assert (last["from_status"], last["to_status"]) == ("ready_for_pickup", "resample")
    assert "ADN insuficiente" not in str(last)


def test_another_patients_history_is_404_like_a_missing_one(audit):
    http, _, appointment_id, sample_id = audit
    assert history(http, "appointments", appointment_id, OTHER_PATIENT).status_code == 404
    assert history(http, "samples", sample_id, OTHER_PATIENT).status_code == 404
    assert history(http, "appointments", 999, SOFIA).status_code == 404


def test_the_patient_cannot_see_transport_or_sample_sets(audit):
    http, *_ = audit
    assert history(http, "sample_sets", 1, SOFIA).status_code == 403
    assert history(http, "daily_routes", 1, SOFIA).status_code == 403


@pytest.mark.parametrize("user", [ADMIN, SUPER_ADMIN])
def test_staff_see_every_field_and_the_author(audit, user):
    http, _, appointment_id, _ = audit
    response = history(http, "appointments", appointment_id, user)
    assert response.status_code == 200
    created, attended = response.json()
    assert (created["actor_name"], attended["actor_name"]) == ("Demo Prueba", "Sistema")
    assert created["changes"]["status"] == [None, "booked"] and "study_id" in created["changes"]
    assert attended["changes"] == {"status": ["booked", "attended"]}
    for entry in response.json():
        with pytest.raises(ValidationError):
            PatientAuditEntryResponse.model_validate(entry)


def test_staff_see_the_items_of_a_sample_set_in_its_history(audit):
    http, engine, _, sample_id = audit
    with Session(engine) as session:
        sets = SQLAlchemySampleSetRepository(session)
        set_id = sets.open_set(False, LATER)
        sets.add_item(set_id, sample_id, 1)
        sets.close(set_id, LATER)
        session.commit()
    entries = history(http, "sample_sets", set_id, ADMIN).json()
    assert [(e["entity"], e["action"]) for e in entries] == [
        ("sample_sets", "create"), ("sample_set_items", "create"), ("sample_sets", "update")]


def test_unknown_entities_and_ids_are_404(audit):
    http, *_ = audit
    assert history(http, "users", 1, SUPER_ADMIN).status_code == 404
    assert history(http, "appointments", 999, ADMIN).status_code == 404
