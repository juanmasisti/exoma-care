"""Registro de auditoría (decisión 021): altas, modificaciones y bajas de logística quedan solas, con quién y qué."""
import json
from datetime import datetime

import pytest
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from app.domain.entities.audit import AUDITED_TABLES, SYSTEM_ACTOR, auditable_changes
from app.domain.entities.logistics import TIMEZONE
from app.infrastructure.database import audit_models
from app.infrastructure.database.audit_models import AuditLogModel
from app.infrastructure.database.logistics_models import AppointmentModel, SampleModel, SampleSetItemModel
from app.infrastructure.database.session import Base
from app.infrastructure.repositories.sqlalchemy_appointment_repository import SQLAlchemyAppointmentRepository
from app.infrastructure.repositories.sqlalchemy_sample_set_repository import SQLAlchemySampleSetRepository
from appointments_setup import ADMIN, NOW, PAID, SOFIA, book, client, login  # noqa: F401
from test_extraction_api import SECRET, RecordingNotifier, extraction, notice, service  # noqa: F401
from test_transport_api import TRANSPORTER, generate, my_route, pick_up, transport  # noqa: F401

USER_NAME = "Demo Prueba"  # nombre y apellido de los usuarios de appointments_setup


def entries(engine, entity=None):
    with Session(engine) as session:
        query = select(AuditLogModel).order_by(AuditLogModel.id)
        if entity:
            query = query.where(AuditLogModel.entity == entity)
        return session.scalars(query).all()


def test_every_audited_table_exists_and_has_an_id():
    for table, parent in AUDITED_TABLES.items():
        assert "id" in Base.metadata.tables[table].primary_key.columns, table
        if parent:
            assert parent[0] in AUDITED_TABLES and parent[1] in Base.metadata.tables[table].c, table


def test_booking_is_a_create_with_every_field_and_the_patient_as_author(client):
    http, engine = client
    appointment_id = book(http).json()["id"]
    [entry] = entries(engine, "appointments")
    assert (entry.entity_id, entry.action, entry.actor_id, entry.actor_name) == (appointment_id, "create", SOFIA,
                                                                                  USER_NAME)
    assert entry.changes["status"] == [None, "booked"]
    assert entry.changes["study_id"] == [None, PAID]
    assert entry.changes["starts_at"] == [None, "2026-11-02T13:00:00+00:00"]
    assert entry.reason is None and entry.parent_entity is None


def test_cancelling_records_old_and_new_values(client):
    http, engine = client
    appointment_id = book(http).json()["id"]
    assert http.delete(f"/api/appointments/{appointment_id}", headers=login(http)).status_code == 204
    entry = entries(engine, "appointments")[-1]
    assert (entry.action, entry.actor_id) == ("update", SOFIA)
    # NOW es el 1/11 a las 10 de Argentina: se guarda en UTC.
    assert entry.changes == {"status": ["booked", "cancelled"], "cancelled_at": [None, "2026-11-01T13:00:00+00:00"]}


def test_attendance_is_signed_by_the_administrative(client):
    http, engine = client
    appointment_id = book(http).json()["id"]
    response = http.patch(f"/api/appointments/{appointment_id}/attendance", json={"attended": False},
                          headers=login(http, ADMIN))
    assert response.status_code == 200
    entry = entries(engine, "appointments")[-1]
    assert (entry.actor_id, entry.actor_name, entry.changes["status"]) == (ADMIN, USER_NAME, ["booked", "absent"])


def test_the_bot_is_system_and_its_secret_is_never_stored(extraction):
    http, engine, _ = extraction
    book(http)
    assert notice(http, "2.5").status_code == 201
    created = {entry.entity: entry for entry in entries(engine) if entry.action == "create"}
    assert {"extraction_notices", "samples"} <= created.keys()
    attended = entries(engine, "appointments")[-1]
    assert attended.changes["status"] == ["booked", "attended"]
    for entry in (created["extraction_notices"], created["samples"], attended):
        assert (entry.actor_id, entry.actor_name) == (None, SYSTEM_ACTOR)
    assert created["samples"].changes["volume_ml"] == [None, "2.5"]
    assert all(SECRET not in json.dumps(entry.changes) for entry in entries(engine))


def test_resampling_keeps_the_reason(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    with Session(engine) as session:
        service(session, RecordingNotifier()).solicitar_remuestreo(PAID, "ADN insuficiente", NOW)
    entry = entries(engine, "samples")[-1]
    assert entry.changes["status"] == ["ready_for_pickup", "discarded"]
    assert entry.changes["is_current"] == [True, False]
    assert (entry.reason, entry.actor_name) == ("ADN insuficiente", SYSTEM_ACTOR)


def test_a_rolled_back_change_leaves_no_record(client):
    http, engine = client
    appointment_id = book(http).json()["id"]
    before = len(entries(engine))
    with Session(engine) as session:
        SQLAlchemyAppointmentRepository(session).finish(appointment_id, "attended")
        session.rollback()
    assert len(entries(engine)) == before


def test_a_conditional_update_that_changes_nothing_is_not_recorded(client):
    http, engine = client
    appointment_id = book(http).json()["id"]
    http.delete(f"/api/appointments/{appointment_id}", headers=login(http))
    before = len(entries(engine))
    with Session(engine) as session:
        assert not SQLAlchemyAppointmentRepository(session).finish(appointment_id, "attended")
        session.commit()
    assert len(entries(engine)) == before


def test_orm_and_statement_deletes_are_recorded_with_the_old_values(client):
    http, engine = client
    first = book(http).json()["id"]
    http.delete(f"/api/appointments/{first}", headers=login(http))
    second = book(http).json()["id"]
    with Session(engine) as session:
        session.delete(session.get(AppointmentModel, first))
        session.execute(delete(AppointmentModel).where(AppointmentModel.id == second))
        session.commit()
    deleted = [entry for entry in entries(engine, "appointments") if entry.action == "delete"]
    assert [entry.entity_id for entry in deleted] == [first, second]
    assert deleted[0].changes["status"] == ["cancelled", None]
    assert deleted[1].changes["status"] == ["booked", None]


def test_sample_set_items_point_to_their_set_and_closing_is_an_update(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    now = datetime(2026, 11, 3, 9, tzinfo=TIMEZONE)
    with Session(engine) as session:
        sample_id = session.scalar(select(SampleModel.id))
        sets = SQLAlchemySampleSetRepository(session)
        set_id = sets.open_set(False, now)
        sets.add_item(set_id, sample_id, 1)
        assert sets.close(set_id, now)
        session.commit()
    [item] = entries(engine, "sample_set_items")
    assert (item.action, item.parent_entity, item.parent_id) == ("create", "sample_sets", set_id)
    created, closed = entries(engine, "sample_sets")
    assert created.changes["status"] == [None, "assembling"]
    assert closed.changes["status"] == ["assembling", "closed"] and closed.changes["version"] == [1, 2]


def test_an_insert_statement_without_returning_is_refused(client):
    _http, engine = client
    with Session(engine) as session, pytest.raises(RuntimeError, match="returning"):
        session.execute(insert(SampleSetItemModel).values(sample_set_id=1, sample_id=1, slot=1))


def test_unaudited_tables_are_not_recorded(client):
    _http, engine = client
    # studies se audita desde el warehouse (tiempos por etapa); users sigue sin auditarse.
    from app.infrastructure.database.models import Usuario
    before = len(entries(engine))  # el armado de la prueba crea estudios, que sí se auditan
    with Session(engine) as session:
        session.execute(update(Usuario).where(Usuario.id == ADMIN).values(phone="111"))
        session.commit()
    assert len(entries(engine)) == before


def test_sensitive_fields_are_dropped():
    changes = {"status": [1, 2], "password_hash": ["a", "b"], "access_token": ["c", "d"], "api_key": ["e", "f"],
               "webhook_secret": ["g", "h"]}
    assert auditable_changes(changes) == {"status": [1, 2]}
    # Por palabra, no por subcadena: una columna legítima con "key" o "hash" en el nombre se guarda.
    assert auditable_changes({"idempotency_key": [1, 2], "file_hash": [3, 4]}) == {"idempotency_key": [1, 2],
                                                                                  "file_hash": [3, 4]}


def test_an_update_whose_rows_changed_while_auditing_undoes_the_request(client, monkeypatch):
    http, engine = client
    appointment_id = book(http).json()["id"]
    before = len(entries(engine))
    # Simula que otro pedido cambió la fila entre la lectura previa y el UPDATE: nada leído, una fila tocada.
    monkeypatch.setattr(audit_models, "_rows", lambda *_args: [])
    with Session(engine) as session, pytest.raises(RuntimeError, match="mientras se auditaba"):
        SQLAlchemyAppointmentRepository(session).finish(appointment_id, "attended")
    monkeypatch.undo()
    assert len(entries(engine)) == before
    with Session(engine) as session:
        assert session.get(AppointmentModel, appointment_id).status == "booked"


def test_the_route_its_stops_and_pickups_are_recorded_with_their_parent_and_author(transport):
    http, engine, _optimizer = transport
    assert generate(http).status_code == 201
    route = my_route(http, engine).json()
    assert pick_up(http, route, 0).status_code == 200
    [created] = [entry for entry in entries(engine, "daily_routes") if entry.entity_id == route["id"]]
    assert (created.action, created.actor_id, created.changes["status"]) == ("create", ADMIN, [None, "pending"])
    stops = [entry for entry in entries(engine, "route_stops") if entry.parent_id == route["id"]]
    assert {entry.parent_entity for entry in stops} == {"daily_routes"}
    picked = [entry for entry in stops if entry.action == "update"]
    # La orden la genera el administrativo; el retiro lo hace el transportista.
    assert [(entry.entity_id, entry.actor_name) for entry in picked] == [(route["stops"][0]["id"], "Demo Transportista")]
    assert picked[0].changes["picked_up_at"][0] is None
    pickups = entries(engine, "route_pickups")
    assert pickups and {entry.parent_id for entry in pickups} == {route["stops"][0]["id"]}
    picked_samples = {entry.changes["sample_id"][1] for entry in pickups}
    moved = [entry for entry in entries(engine, "samples") if entry.entity_id in picked_samples
             and entry.changes.get("status") == ["ready_for_pickup", "with_transporter"]]
    assert len(moved) == len(picked_samples) and {entry.actor_id for entry in moved} == {TRANSPORTER}
