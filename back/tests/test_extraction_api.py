"""Aviso de extracción del bot, remuestreo y seguimiento del estudio (T03)."""
import logging
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes import extraction as extraction_routes
from app.api.routes.extraction import get_resample_notifier
from app.domain.entities.logistics import TIMEZONE
from app.domain.entities.study import BIOINFORMATICS_STATUSES, StudyStatus
from app.infrastructure.database.logistics_models import (
    AppointmentModel, ExtractionNoticeModel, SampleEventModel, SampleModel,
)
from app.infrastructure.database.models import Paciente
from app.infrastructure.database.study_models import StudyModel
from app.infrastructure.email_resample_notifier import EmailResampleNotifier
from app.infrastructure.repositories.sqlalchemy_appointment_repository import SQLAlchemyAppointmentRepository
from app.infrastructure.repositories.sqlalchemy_sample_repository import SQLAlchemySampleRepository
from app.infrastructure.repositories.sqlalchemy_study_repository import SQLAlchemyStudyRepository
from app.main import app
from app.use_cases.bioinformatics import RESULT_AVAILABLE_STATUS
from app.use_cases.extraction import (
    READY_FOR_PICKUP, REQUIRES_RESAMPLE, Conflict, ExtractionService, NotFound, tracking_stage,
)
from app.use_cases.studies import StudyService
from appointments_setup import (
    ADMIN, AUTHORIZED, DOCTOR, MONDAY_10, OTHER_PATIENT, OTHERS_STUDY, PAID, SOFIA, book, client, login,  # noqa: F401
    study_status,
)

SECRET = "extraction-webhook-test-secret"
HEADERS = {"X-Webhook-Secret": SECRET}
TAKEN_AT = "2026-11-02T10:05:00-03:00"
LATER = datetime(2026, 11, 3, 9, tzinfo=TIMEZONE)


class RecordingNotifier:
    def __init__(self):
        self.calls = []

    def avisar_remuestreo(self, study_id, sample_id, motivo):
        self.calls.append((study_id, sample_id, motivo))


@pytest.fixture
def extraction(client, monkeypatch):
    http, engine = client
    monkeypatch.setenv("EXTRACTION_WEBHOOK_SECRET", SECRET)
    notifier = RecordingNotifier()
    app.dependency_overrides[get_resample_notifier] = lambda: notifier
    return http, engine, notifier


def notice(http, volume="2.0", external_id="bot-1", code="EST-000001", headers=HEADERS):
    return http.post("/api/webhooks/extraction", headers=headers,
                     json={"external_id": external_id, "study_code": code, "volume_ml": volume, "taken_at": TAKEN_AT})


def quality_resample(http, study_id=PAID, motivo="ADN degradado", user=ADMIN):
    return http.post(f"/api/solicitudes-estudio/{study_id}/muestras/remuestreo", headers=login(http, user),
                     json={"motivo": motivo})


def extract_and_resample(http, volume="2.5", external_id="bot-1", motivo="ADN degradado"):
    """Extracción con muestra vigente y remuestreo por falta de calidad pedido por el administrativo."""
    assert notice(http, volume, external_id=external_id).status_code == 201
    assert quality_resample(http, motivo=motivo).status_code == 200


def rows(engine, model):
    with Session(engine) as session:
        return session.scalars(select(model).order_by(model.id)).all()


def count(engine, model):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model))


def service(session, notifier):
    return ExtractionService(SQLAlchemySampleRepository(session), SQLAlchemyAppointmentRepository(session),
                             StudyService(SQLAlchemyStudyRepository(session)), notifier)


def test_2_ml_leaves_the_sample_ready_and_the_appointment_attended(extraction):
    http, engine, notifier = extraction
    appointment_id = book(http).json()["id"]
    response = notice(http, "2.0")
    assert response.status_code == 201
    [sample] = rows(engine, SampleModel)
    assert response.json() == {"sample_id": sample.id, "sample_status": "ready_for_pickup",
                               "study_status": "listo_para_retirar"}
    assert (sample.study_id, sample.appointment_id, sample.volume_ml, sample.is_current) == (
        PAID, appointment_id, Decimal("2.00"), True)
    [event] = rows(engine, SampleEventModel)
    assert (event.from_status, event.to_status, event.actor_id) == (None, "ready_for_pickup", None)
    assert study_status(engine, PAID) == "listo_para_retirar"
    assert rows(engine, AppointmentModel)[0].status == "attended"
    assert notifier.calls == []
    # El turno ya se cerró: el paciente no puede cancelarlo después de la extracción.
    assert http.delete(f"/api/appointments/{appointment_id}", headers=login(http)).status_code == 409


def test_a_low_volume_no_longer_discards_the_sample(extraction):
    http, engine, notifier = extraction
    book(http)
    response = notice(http, "0.5")
    assert response.status_code == 201
    assert (response.json()["sample_status"], response.json()["study_status"]) == (
        "ready_for_pickup", "listo_para_retirar")
    [sample] = rows(engine, SampleModel)
    assert (sample.status, sample.is_current, sample.volume_ml) == ("ready_for_pickup", True, Decimal("0.50"))
    assert notifier.calls == []


def test_admin_requests_a_quality_resample(extraction):
    http, engine, notifier = extraction
    book(http)
    notice(http, "2.5")
    response = quality_resample(http, motivo="  ADN degradado  ")
    assert (response.status_code, response.json()) == (200, {"study_id": PAID, "study_status": "requiere_remuestreo"})
    [sample] = rows(engine, SampleModel)
    assert (sample.status, sample.is_current) == ("discarded", False)
    discard = rows(engine, SampleEventModel)[-1]
    assert (discard.from_status, discard.to_status, discard.reason, discard.actor_id) == (
        "ready_for_pickup", "discarded", "ADN degradado", ADMIN)
    assert study_status(engine, PAID) == "requiere_remuestreo"
    assert notifier.calls == [(PAID, sample.id, "ADN degradado")]
    # Ya no hay muestra vigente: un segundo pedido no vuelve a descartar ni a avisar.
    assert quality_resample(http).status_code == 404
    assert len(notifier.calls) == 1


def test_quality_resample_from_the_central_lab(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    with Session(engine) as session:
        session.execute(SampleModel.__table__.update().values(status="received"))
        session.commit()
    assert quality_resample(http).status_code == 200
    assert study_status(engine, PAID) == "requiere_remuestreo"


@pytest.mark.parametrize("sample_status", ["with_transporter", "in_sample_set", "in_transit_to_sequencing_lab"])
def test_quality_resample_is_rejected_with_the_transporter_or_once_in_a_sample_set(extraction, sample_status):
    http, engine, notifier = extraction
    book(http)
    notice(http, "2.5")
    with Session(engine) as session:
        session.execute(SampleModel.__table__.update().values(status=sample_status))
        session.commit()
    response = quality_resample(http)
    assert response.status_code == 409
    assert sample_status in response.json()["detail"]
    assert study_status(engine, PAID) == "listo_para_retirar"
    assert notifier.calls == []


def test_quality_resample_rules(extraction):
    http, engine, notifier = extraction
    assert quality_resample(http).status_code == 404  # sin muestra vigente
    book(http)
    notice(http, "2.5")
    for motivo in ("", "   ", "x" * 501):
        assert quality_resample(http, motivo=motivo).status_code == 422
    for user in (DOCTOR, SOFIA):
        assert quality_resample(http, user=user).status_code == 403
    assert http.post(f"/api/solicitudes-estudio/{PAID}/muestras/remuestreo", json={"motivo": "x"}).status_code == 401
    with Session(engine) as session:
        session.execute(StudyModel.__table__.update().values(status=RESULT_AVAILABLE_STATUS))
        session.commit()
    assert quality_resample(http).status_code == 409
    [sample] = rows(engine, SampleModel)
    assert (sample.status, sample.is_current) == ("ready_for_pickup", True)
    assert notifier.calls == []


def test_repeated_notice_returns_the_same_result_without_duplicating(extraction, caplog):
    http, engine, notifier = extraction
    book(http)
    first = notice(http, "2.5")
    again = notice(http, "2.5")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    with caplog.at_level(logging.WARNING, logger="app.use_cases.extraction"):
        assert notice(http, "2.50").status_code == 200  # mismo volumen con otro formato: no es otro contenido
        assert caplog.text == ""
        different = notice(http, "3.0")
    assert (different.status_code, different.json()) == (200, first.json())
    assert "bot-1 repetido con otro contenido" in caplog.text
    counts = count(engine, ExtractionNoticeModel), count(engine, SampleModel), count(engine, SampleEventModel)
    assert counts == (1, 1, 1)
    assert notifier.calls == []


def test_webhook_requires_the_shared_secret(extraction, monkeypatch):
    http, engine, _ = extraction
    book(http)
    for headers in ({}, {"X-Webhook-Secret": "wrong"}, login(http)):  # un token de usuario no alcanza
        response = notice(http, headers=headers)
        assert response.status_code == 401
        assert response.json()["detail"] == "Aviso de extracción no autorizado."
    # Sin secreto el cuerpo no se valida: 401 y no 422.
    assert http.post("/api/webhooks/extraction", json={}).status_code == 401
    monkeypatch.setenv("EXTRACTION_WEBHOOK_SECRET", "")
    assert notice(http, headers={"X-Webhook-Secret": ""}).status_code == 401
    assert count(engine, ExtractionNoticeModel) == 0
    assert study_status(engine, PAID) == "turno_sacado"


@pytest.mark.parametrize("volume", ["NaN", "Infinity", "-Infinity", 0, "-1", "1.999", "1000", True, "abc"])
def test_invalid_volume_is_rejected(extraction, volume):
    http, engine, _ = extraction
    book(http)
    assert notice(http, volume).status_code == 422
    assert count(engine, ExtractionNoticeModel) == 0


def test_taken_at_without_timezone_is_rejected(extraction):
    http, engine, _ = extraction
    book(http)
    response = http.post("/api/webhooks/extraction", headers=HEADERS, json={
        "external_id": "bot-1", "study_code": "EST-000001", "volume_ml": "2.0", "taken_at": "2026-11-02T10:05:00"})
    assert response.status_code == 422
    assert count(engine, ExtractionNoticeModel) == 0


def test_notifier_failure_does_not_undo_the_notice(extraction, caplog):
    http, engine, _ = extraction

    class FailingNotifier:
        def avisar_remuestreo(self, study_id, sample_id, motivo):
            raise RuntimeError("avisos caído")

    app.dependency_overrides[get_resample_notifier] = FailingNotifier
    book(http)
    with caplog.at_level(logging.ERROR, logger="app.use_cases.extraction"):
        extract_and_resample(http)
    assert "No se pudo avisar el remuestreo del estudio 1." in caplog.text
    assert study_status(engine, PAID) == "requiere_remuestreo"
    assert count(engine, SampleModel) == 1


def test_notice_rules(extraction):
    http, engine, _ = extraction
    assert notice(http, code="EST-000999").status_code == 404
    assert notice(http, code="EST-1").status_code == 404
    # Pagado pero sin turno: no espera una extracción.
    response = notice(http)
    assert (response.status_code, response.json()["detail"]) == (409, "El estudio no está esperando una extracción.")
    appointment_id = book(http).json()["id"]
    http.patch(f"/api/appointments/{appointment_id}/attendance", headers=login(http, ADMIN), json={"attended": False})
    response = notice(http)
    assert response.status_code == 409
    assert response.json()["detail"] == "El estudio no tiene un turno reservado o asistido para esta extracción."
    # Un aviso rechazado no queda guardado: el bot puede reintentar con el mismo id.
    assert count(engine, ExtractionNoticeModel) == 0
    assert study_status(engine, PAID) == "turno_sacado"


def test_notice_uses_an_appointment_already_marked_attended(extraction):
    http, engine, _ = extraction
    appointment_id = book(http).json()["id"]
    http.patch(f"/api/appointments/{appointment_id}/attendance", headers=login(http, ADMIN), json={"attended": True})
    assert notice(http).status_code == 201
    assert rows(engine, SampleModel)[0].appointment_id == appointment_id


def test_resample_keeps_the_same_study_and_history(extraction):
    http, engine, _ = extraction
    book(http)
    extract_and_resample(http, external_id="bot-1")
    studies = count(engine, StudyModel)
    rebooked = book(http, starts_at="2026-11-04T10:00:00-03:00")
    assert rebooked.status_code == 201
    assert study_status(engine, PAID) == "turno_sacado"
    assert notice(http, "2.5", external_id="bot-2").status_code == 201
    first, second = rows(engine, SampleModel)
    assert (first.status, first.is_current) == ("discarded", False)
    assert (second.status, second.is_current) == ("ready_for_pickup", True)
    assert second.appointment_id == rebooked.json()["id"]
    assert count(engine, StudyModel) == studies  # mismo estudio: no se crea otro ni se vuelve a pagar
    assert study_status(engine, PAID) == "listo_para_retirar"


def test_resample_with_a_new_appointment_earlier_than_the_attended_one(extraction):
    # El turno viejo (asistido, muestra descartada) tiene fecha posterior al nuevo reservado:
    # el aviso tiene que ir al reservado, no al de fecha más tardía.
    http, engine, _ = extraction
    old = book(http, starts_at="2026-11-04T10:00:00-03:00").json()["id"]
    extract_and_resample(http, external_id="bot-1")
    new = book(http, starts_at=MONDAY_10).json()["id"]
    assert notice(http, "2.5", external_id="bot-2").status_code == 201
    first, second = rows(engine, SampleModel)
    assert (first.appointment_id, second.appointment_id) == (old, new)
    assert {appointment.id: appointment.status for appointment in rows(engine, AppointmentModel)} == {
        old: "attended", new: "attended"}


def test_an_attended_appointment_that_already_has_a_sample_is_not_reused(extraction):
    # Remuestreo con el turno nuevo marcado ausente: el aviso no puede colgarse del viejo, que ya tiene muestra.
    http, engine, _ = extraction
    book(http, starts_at="2026-11-04T10:00:00-03:00")
    extract_and_resample(http, external_id="bot-1")
    new = book(http).json()["id"]
    http.patch(f"/api/appointments/{new}/attendance", headers=login(http, ADMIN), json={"attended": False})
    response = notice(http, "2.5", external_id="bot-2")
    assert response.status_code == 409
    assert response.json()["detail"] == "El estudio no tiene un turno reservado o asistido para esta extracción."
    assert count(engine, SampleModel) == 1


def test_solicitar_remuestreo_discards_the_current_sample(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    notifier = RecordingNotifier()
    with Session(engine) as session:
        service(session, notifier).solicitar_remuestreo(PAID, "ADN insuficiente", LATER, actor_id=ADMIN)
    [sample] = rows(engine, SampleModel)
    assert (sample.status, sample.is_current) == ("discarded", False)
    discard = rows(engine, SampleEventModel)[-1]
    assert (discard.from_status, discard.to_status, discard.reason, discard.actor_id) == (
        "ready_for_pickup", "discarded", "ADN insuficiente", ADMIN)
    assert study_status(engine, PAID) == "requiere_remuestreo"
    assert notifier.calls == [(PAID, sample.id, "ADN insuficiente")]
    # El estudio queda habilitado para sacar un turno nuevo.
    assert book(http, starts_at="2026-11-04T10:00:00-03:00").status_code == 201


def test_solicitar_remuestreo_rules(extraction):
    http, engine, _ = extraction
    notifier = RecordingNotifier()
    with Session(engine) as session:
        with pytest.raises(NotFound):
            service(session, notifier).solicitar_remuestreo(PAID, "ADN insuficiente", LATER)
        with pytest.raises(ValueError):
            service(session, notifier).solicitar_remuestreo(PAID, "  ", LATER)
    book(http)
    notice(http, "2.5")
    with Session(engine) as session:
        session.execute(SampleModel.__table__.update().values(status="with_transporter"))
        session.commit()
        with pytest.raises(Conflict, match="with_transporter"):
            service(session, notifier).solicitar_remuestreo(PAID, "ADN insuficiente", LATER)
    assert study_status(engine, PAID) == "listo_para_retirar"
    assert notifier.calls == []


class RecordingAvisos:
    """Doble de EnviarNotificacionUseCase (Camila): guarda lo que se mandaría, sin salir a internet."""

    def __init__(self, error=None):
        self.sent = []
        self.error = error

    async def execute(self, datos):
        if self.error:
            raise self.error
        self.sent.append(datos)


@pytest.fixture
def email_avisos(extraction, monkeypatch):
    """Usa el notifier real de la ruta, con el caso de uso de avisos reemplazado por el doble."""
    avisos = RecordingAvisos()
    monkeypatch.setattr(extraction_routes, "get_notification_service", lambda: None)
    monkeypatch.setattr(extraction_routes, "get_enviar_notificacion_use_case", lambda session, service: avisos)
    del app.dependency_overrides[get_resample_notifier]
    return avisos


def test_resample_email_goes_to_patient_and_physician(extraction, email_avisos):
    http, engine, _ = extraction
    with Session(engine) as session:
        session.get(Paciente, 1).created_by_physician_id = DOCTOR
        session.commit()
    book(http)
    extract_and_resample(http, motivo="ADN degradado")
    [sample] = rows(engine, SampleModel)
    [datos] = email_avisos.sent
    assert datos.destinatarios == ["demo1@example.test", "demo4@example.test"]
    assert datos.idempotency_key == f"remuestreo-{PAID}-{sample.id}"
    assert datos.referencia == str(PAID)
    assert datos.asunto == "Hay que repetir la extracción del estudio EST-000001"
    assert "EST-000001" in datos.mensaje
    assert "Motivo: ADN degradado" in datos.mensaje
    assert "sacar un turno nuevo" in datos.mensaje
    assert "Sofía" not in datos.mensaje and "45000001" not in datos.mensaje


def test_resample_email_outside_the_threadpool(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    avisos = RecordingAvisos()
    with Session(engine) as session:
        notifier = EmailResampleNotifier(SQLAlchemyStudyRepository(session), lambda: avisos)
        service(session, notifier).solicitar_remuestreo(PAID, "ADN insuficiente", LATER)
    [sample] = rows(engine, SampleModel)
    [datos] = avisos.sent
    assert datos.destinatarios == ["demo1@example.test"]  # sin médico: solo el paciente
    assert datos.idempotency_key == f"remuestreo-{PAID}-{sample.id}"
    assert "Motivo: ADN insuficiente" in datos.mensaje


@pytest.mark.parametrize("break_avisos", ["send_fails", "missing_api_key"])
def test_email_failure_does_not_break_the_webhook(extraction, monkeypatch, caplog, break_avisos):
    http, engine, _ = extraction
    del app.dependency_overrides[get_resample_notifier]
    if break_avisos == "send_fails":
        failing = RecordingAvisos(error=RuntimeError("avisos caído"))
        monkeypatch.setattr(extraction_routes, "get_notification_service", lambda: None)
        monkeypatch.setattr(extraction_routes, "get_enviar_notificacion_use_case", lambda session, service: failing)
    else:
        # Vacía y no ausente: así el .env local no la completa y el cliente real falla antes de salir a internet.
        monkeypatch.setenv("NOTIFICATIONS_API_KEY", "")
    book(http)
    with caplog.at_level(logging.ERROR, logger="app.use_cases.extraction"):
        extract_and_resample(http)
    assert "No se pudo avisar el remuestreo del estudio 1." in caplog.text
    assert study_status(engine, PAID) == "requiere_remuestreo"
    assert http.get(f"/api/studies/{PAID}/tracking", headers=login(http)).status_code == 200


def test_resample_email_without_patient_email_is_skipped(caplog):
    class NoRecipients:
        def notification_recipients(self, study_id):
            return []

    avisos = RecordingAvisos()
    with caplog.at_level(logging.WARNING, logger="app.infrastructure.email_resample_notifier"):
        EmailResampleNotifier(NoRecipients(), lambda: avisos).avisar_remuestreo(PAID, 7, "ADN insuficiente")
    assert avisos.sent == []
    assert "no tiene mail del paciente" in caplog.text


def test_tracking_shows_the_samples_and_the_resample(extraction):
    http, engine, _ = extraction
    book(http)
    extract_and_resample(http, volume="1.9", motivo="ADN degradado")
    response = http.get(f"/api/studies/{PAID}/tracking", headers=login(http))
    assert response.status_code == 200
    body = response.json()
    assert {key: body[key] for key in ("study_id", "code", "status", "stage", "requires_new_extraction")} == {
        "study_id": PAID, "code": "EST-000001", "status": "requiere_remuestreo", "stage": "resample",
        "requires_new_extraction": True}
    [sample] = body["samples"]
    assert (sample["volume_ml"], sample["status"], sample["is_current"]) == ("1.90", "discarded", False)
    assert sorted((event["from_status"] or "", event["to_status"], event["reason"] or "")
                  for event in sample["events"]) == [
        ("", "ready_for_pickup", ""), ("ready_for_pickup", "discarded", "ADN degradado")]
    without_samples = http.get(f"/api/studies/{AUTHORIZED}/tracking", headers=login(http)).json()
    assert (without_samples["requires_new_extraction"], without_samples["samples"]) == (False, [])


def test_tracking_permissions(extraction):
    http, _, _ = extraction
    assert http.get(f"/api/studies/{PAID}/tracking").status_code == 401
    assert http.get(f"/api/studies/{PAID}/tracking", headers=login(http, DOCTOR)).status_code == 403
    for study_id in (PAID, 999):
        assert http.get(f"/api/studies/{study_id}/tracking", headers=login(http, OTHER_PATIENT)).status_code == 404
    assert http.get(f"/api/studies/{PAID}/tracking", headers=login(http, SOFIA)).status_code == 200


@pytest.mark.parametrize("sample_status, stage", [
    (None, "extraction"), ("ready_for_pickup", "ready_for_pickup"), ("with_transporter", "to_lab"),
    ("received", "central_lab"), ("in_sample_set", "central_lab"), ("in_transit_to_sequencing_lab", "to_sequencing_lab"),
])
def test_stage_follows_the_current_sample(sample_status, stage):
    assert tracking_stage(READY_FOR_PICKUP, sample_status) == stage


def test_stage_after_the_trip_follows_the_study_status():
    # Estados de bioinformática tomados de sus constantes, no escritos a mano.
    stages = {status: tracking_stage(status, "in_transit_to_sequencing_lab") for status in BIOINFORMATICS_STATUSES}
    assert stages == {StudyStatus.IN_BIOINFORMATICS: "data_received", StudyStatus.UNDER_ANALYSIS: "analysis"}
    assert tracking_stage(RESULT_AVAILABLE_STATUS, "in_transit_to_sequencing_lab") == "result_available"
    assert tracking_stage(REQUIRES_RESAMPLE, None) == "resample"


def test_tracking_brings_the_date_of_each_stage_of_the_current_sample(extraction):
    http, engine, _ = extraction
    book(http)
    notice(http, "2.5")
    tracking = http.get(f"/api/studies/{PAID}/tracking", headers=login(http, SOFIA)).json()
    assert tracking["stage_dates"] == {"ready_for_pickup": "2026-11-02T10:05:00-03:00"}
    [sample] = rows(engine, SampleModel)
    with Session(engine) as session:
        samples = SQLAlchemySampleRepository(session)
        samples.change_status([sample.id], "ready_for_pickup", "with_transporter", LATER)
        samples.change_status([sample.id], "with_transporter", "received", LATER.replace(hour=15))
        samples.change_status([sample.id], "received", "in_sample_set", LATER.replace(hour=16))
        session.commit()
    tracking = http.get(f"/api/studies/{PAID}/tracking", headers=login(http, SOFIA)).json()
    # central_lab es la primera vez que llegó (received), no cuando entró al lote.
    assert tracking["stage_dates"] == {"ready_for_pickup": "2026-11-02T10:05:00-03:00",
                                       "to_lab": "2026-11-03T09:00:00-03:00",
                                       "central_lab": "2026-11-03T15:00:00-03:00"}


def test_after_a_resample_there_are_no_stage_dates_until_the_new_sample(extraction):
    http, engine, _ = extraction
    book(http)
    extract_and_resample(http)  # la muestra se descartó: no hay muestra vigente
    tracking = http.get(f"/api/studies/{PAID}/tracking", headers=login(http, SOFIA)).json()
    assert (tracking["stage"], tracking["stage_dates"]) == ("resample", {})


def test_my_trackings_list_own_studies_with_a_sample(extraction):
    http, _, _ = extraction
    assert http.get("/api/studies/tracking/mine", headers=login(http)).json() == []
    book(http)
    extract_and_resample(http)
    assert book(http, OTHERS_STUDY, starts_at="2026-11-02T11:00:00-03:00", user=OTHER_PATIENT).status_code == 201
    assert notice(http, "2.5", external_id="bot-2", code="EST-000005").status_code == 201
    response = http.get("/api/studies/tracking/mine", headers=login(http))
    assert response.status_code == 200
    # El estudio autorizado sin muestra y el de otro paciente no aparecen.
    assert response.json() == [{"study_id": PAID, "code": "EST-000001", "status": "requiere_remuestreo",
                                "stage": "resample", "requires_new_extraction": True}]
    book(http, starts_at="2026-11-04T10:00:00-03:00")
    [rebooked] = http.get("/api/studies/tracking/mine", headers=login(http)).json()
    assert (rebooked["stage"], rebooked["requires_new_extraction"]) == ("extraction", False)
    # Una descartada y una vigente: una sola fila, con la etapa de la vigente.
    assert notice(http, "2.0", external_id="bot-3").status_code == 201
    [resampled] = http.get("/api/studies/tracking/mine", headers=login(http)).json()
    assert (resampled["study_id"], resampled["stage"]) == (PAID, "ready_for_pickup")


def test_my_trackings_permissions(extraction):
    http, _, _ = extraction
    assert http.get("/api/studies/tracking/mine").status_code == 401
    assert http.get("/api/studies/tracking/mine", headers=login(http, DOCTOR)).status_code == 403


def test_repeated_legacy_notice_keeps_the_status_the_sample_was_born_with(extraction):
    # Antes de quitar el mínimo de volumen una muestra con poco volumen nacía descartada: repetir ese aviso
    # tiene que devolver lo mismo que la primera vez, no "lista para retirar".
    http, engine, _ = extraction
    book(http)
    assert notice(http, "1.5").status_code == 201
    with Session(engine) as session:
        session.execute(SampleModel.__table__.update().values(status="discarded", is_current=False))
        session.execute(SampleEventModel.__table__.update().where(SampleEventModel.from_status.is_(None))
                        .values(to_status="discarded"))
        session.commit()
    repeated = notice(http, "1.5")
    assert repeated.status_code == 200
    assert repeated.json()["sample_status"] == "discarded"
    assert repeated.json()["study_status"] == "requiere_remuestreo"
