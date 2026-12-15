"""Endpoints de solicitudes de estudio, pagos y cupones, con servicios en memoria."""

from decimal import Decimal

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from study_request_fakes import (
    FakeCoupons,
    FakeGeneCatalog,
    FakeInsurance,
    InMemoryStudyRequestRepository,
)

from app.api.catalog_dependencies import get_current_user
from app.api.study_dependencies import (
    get_coupon_service,
    get_study_payment_service,
    get_study_request_service,
)
from app.domain.entities.roles import UserRole
from app.domain.entities.study import StudyStatus
from app.domain.entities.user import AuthenticatedUser
from app.main import app
from app.use_cases.coupons import CouponService
from app.use_cases.study_payments import StudyPaymentService
from app.use_cases.study_requests import StudyRequestService

USERS = {
    "physician": AuthenticatedUser(10, "medico@demo.test", UserRole.TREATING_PHYSICIAN),
    "other_physician": AuthenticatedUser(11, "medico2@demo.test", UserRole.TREATING_PHYSICIAN),
    "admin": AuthenticatedUser(20, "admin@demo.test", UserRole.LAB_ADMINISTRATOR),
    "manager": AuthenticatedUser(30, "gerente@demo.test", UserRole.MEDICAL_MANAGER),
    "patient": AuthenticatedUser(40, "paciente@demo.test", UserRole.PATIENT),
    "other_patient": AuthenticatedUser(41, "paciente2@demo.test", UserRole.PATIENT),
    "bio": AuthenticatedUser(50, "bio@demo.test", UserRole.BIOINFORMATICIAN),
    "superadmin": AuthenticatedUser(21, "superadmin@demo.test", UserRole.SUPER_ADMIN),
}
PDF = b"%PDF-1.4 contenido de prueba"
BASE = "/api/solicitudes-estudio"


def as_user(name):
    return {"X-Test-User": name}


class FakeSamples:
    """Muestras en memoria con el contrato mínimo que usa el cambio manual de estado."""

    def __init__(self):
        self.samples: dict[int, dict] = {}

    def agregar(self, sample_id, study_id, status="ready_for_pickup"):
        self.samples[sample_id] = {
            "id": sample_id, "study_id": study_id, "status": status,
            "is_current": status != "discarded", "volume_ml": Decimal("3.5"), "events": [],
        }

    def samples_with_events(self, study_id):
        return [
            {**s, "events": list(s["events"])}
            for s in sorted(self.samples.values(), key=lambda s: s["id"]) if s["study_id"] == study_id
        ]

    def change_status(self, sample_ids, from_status, to_status, at, actor_id=None):
        changed = 0
        for sample_id in sample_ids:
            sample = self.samples.get(sample_id)
            if sample and sample["status"] == from_status:
                sample["status"] = to_status
                self.add_event(sample_id, from_status, to_status, at, actor_id)
                changed += 1
        return changed

    def discard(self, sample_id, from_status, reason=None):
        sample = self.samples.get(sample_id)
        if not sample or sample["status"] != from_status:
            return False
        sample.update(status="discarded", is_current=False)
        return True

    def add_event(self, sample_id, from_status, to_status, at, actor_id=None, reason=None):
        self.samples[sample_id]["events"].append(
            {"from_status": from_status, "to_status": to_status, "at": at, "actor_id": actor_id, "reason": reason}
        )

    def commit(self):
        pass

    def rollback(self):
        pass


client_repo: dict = {}


@pytest.fixture
def client():
    repo = InMemoryStudyRequestRepository()
    client_repo["repo"] = repo
    repo.add_physician(10)
    repo.add_physician(11)
    repo.add_patient(1, "Paciente Demo", 40)
    repo.add_patient(2, "Otra Paciente", 41)
    genes, insurance, gateway = FakeGeneCatalog(), FakeInsurance(), FakeCoupons()
    samples = FakeSamples()
    client_repo["samples"] = samples
    requests = StudyRequestService(repo, genes, samples=samples)
    payments = StudyPaymentService(repo, insurance, gateway)
    coupons = CouponService(repo, gateway, "G-TEST")

    def current_user(request: Request):
        name = request.headers.get("x-test-user")
        if name is None:
            raise HTTPException(status_code=401, detail="sin sesión")
        return USERS[name]

    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_study_request_service] = lambda: requests
    app.dependency_overrides[get_study_payment_service] = lambda: payments
    app.dependency_overrides[get_coupon_service] = lambda: coupons
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def create_study(client, codes=("FABRY",), extra=(), patient_id=1, user="physician"):
    response = client.post(
        BASE,
        json={"patient_id": patient_id, "pathology_codes": list(codes), "additional_genes": list(extra)},
        headers=as_user(user),
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def budgeted(client, **kwargs):
    study_id = create_study(client, **kwargs)
    assert client.post(f"{BASE}/{study_id}/presupuesto", headers=as_user("admin")).status_code == 201
    return study_id


def test_requires_authentication(client):
    assert client.get(BASE).status_code == 401
    assert client.post(BASE, json={}).status_code == 401


def test_physician_creates_and_reads_study(client):
    study_id = create_study(client, codes=("TEST-A", "TEST-B"), extra=("EXTRA1",))
    detail = client.get(f"{BASE}/{study_id}", headers=as_user("physician")).json()
    assert detail["status"] == "creado"
    assert {g["symbol"] for g in detail["genes"]} == {"GENA1", "GENA2", "GENB1", "SHARED1", "EXTRA1"}
    assert detail["estimated_budget"]["total_cents"] == 50000


def test_create_is_restricted_to_physicians_and_validates_input(client):
    body = {"patient_id": 1, "pathology_codes": ["FABRY"]}
    for role in ("patient", "admin", "manager", "bio"):
        assert client.post(BASE, json=body, headers=as_user(role)).status_code == 403
    headers = as_user("physician")
    assert client.post(BASE, json={"patient_id": 1, "pathology_codes": []}, headers=headers).status_code == 422
    assert client.post(BASE, json={**body, "extra": 1}, headers=headers).status_code == 422
    assert client.post(BASE, json={**body, "patient_id": 99}, headers=headers).status_code == 404
    assert client.post(BASE, json={**body, "pathology_codes": ["NOPE"]}, headers=headers).status_code == 422
    assert client.post(BASE, json={**body, "additional_genes": ["NOEXISTE"]}, headers=headers).status_code == 422


def test_read_access_is_limited_to_owners_and_staff(client):
    study_id = create_study(client)
    url = f"{BASE}/{study_id}"
    for role in ("physician", "admin", "patient"):
        assert client.get(url, headers=as_user(role)).status_code == 200
    for role in ("other_physician", "other_patient", "manager"):
        assert client.get(url, headers=as_user(role)).status_code == 403
    # Bioinformática abre el detalle (estudio de origen de un reanálisis), pero no el listado.
    assert client.get(url, headers=as_user("bio")).status_code == 200
    assert client.get(BASE, headers=as_user("bio")).status_code == 403
    assert client.get(f"{BASE}/999", headers=as_user("admin")).status_code == 404


def test_catalog_and_gene_search_for_physicians_only(client):
    assert client.get(f"{BASE}/catalogo", headers=as_user("physician")).status_code == 200
    assert client.get(f"{BASE}/catalogo", headers=as_user("patient")).status_code == 403
    assert client.get(f"{BASE}/genes", params={"q": "EXTRA"}, headers=as_user("physician")).json()[:2] == ["EXTRA1", "EXTRA2"]
    assert client.get(f"{BASE}/genes", headers=as_user("physician")).status_code == 422


def test_budget_is_issued_by_administrativo_only_and_once(client):
    study_id = create_study(client)
    url = f"{BASE}/{study_id}/presupuesto"
    for role in ("physician", "patient", "manager"):
        assert client.post(url, headers=as_user(role)).status_code == 403
    assert client.get(url, headers=as_user("admin")).status_code == 404
    created = client.post(url, headers=as_user("admin"))
    assert created.status_code == 201 and created.json()["total_cents"] == 50000
    assert client.post(url, headers=as_user("admin")).status_code == 409
    assert client.get(url, headers=as_user("patient")).json()["total_cents"] == 50000
    assert client.get(url, headers=as_user("other_patient")).status_code == 403


def _traveling(client):
    study_id = create_study(client)
    client_repo["repo"].set_study(study_id, status=StudyStatus.IN_TRANSIT_TO_KOREA)
    return study_id


def test_data_reception_admin_only_once_and_idempotent(client):
    study_id = _traveling(client)
    url = f"{BASE}/{study_id}/recepcion-datos"
    assert client.post(url).status_code == 401
    for role in ("physician", "patient", "manager", "bio"):
        assert client.post(url, headers=as_user(role)).status_code == 403

    received = client.post(url, headers=as_user("admin"))
    assert received.status_code == 200, received.text
    detail = received.json()
    assert detail["id"] == study_id and detail["status"] == "en_area_bioinformatica"
    assert detail["data_received_at"] and detail["data_received_by_user_id"] == 20
    assert detail["patient_id"] == 1
    assert [p["code"] for p in detail["pathologies"]] == ["FABRY"]

    # Reintento (incluso de superadmin u otro administrativo): no duplica ni cambia responsable.
    retry = client.post(url, headers=as_user("superadmin"))
    assert retry.status_code == 200
    assert retry.json()["data_received_at"] == detail["data_received_at"]
    assert retry.json()["data_received_by_user_id"] == 20

    # Ya en análisis: la repetición no retrocede el estudio.
    client_repo["repo"].set_study(study_id, status=StudyStatus.UNDER_ANALYSIS)
    again = client.post(url, headers=as_user("admin"))
    assert again.status_code == 200
    assert again.json()["status"] == "en_analisis"
    assert again.json()["data_received_by_user_id"] == 20


def test_data_reception_superadmin_also_registers(client):
    study_id = _traveling(client)
    detail = client.post(f"{BASE}/{study_id}/recepcion-datos", headers=as_user("superadmin")).json()
    assert detail["status"] == "en_area_bioinformatica"
    assert detail["data_received_by_user_id"] == 21


def test_data_reception_conflict_outside_travel_and_not_found(client):
    url = f"{BASE}/999/recepcion-datos"
    assert client.post(url, headers=as_user("admin")).status_code == 404
    for status in (
        StudyStatus.CREATED,
        StudyStatus.PAID,
        StudyStatus.APPOINTMENT_BOOKED,
        StudyStatus.READY_FOR_PICKUP,
        StudyStatus.RESULT_AVAILABLE,
    ):
        study_id = create_study(client)
        client_repo["repo"].set_study(study_id, status=status)
        assert client.post(f"{BASE}/{study_id}/recepcion-datos", headers=as_user("admin")).status_code == 409


def test_coupon_assignment_and_retired_simulated_payment(client):
    study_id = budgeted(client)
    manager, physician, patient = as_user("manager"), as_user("physician"), as_user("patient")

    batch = client.post("/api/cupones/lote", json={"cantidad": 1, "porcentaje_descuento": 10}, headers=manager)
    assert batch.status_code == 201
    code = batch.json()[0]["code"]
    assert client.post(f"/api/cupones/{code}/asignar-medico", json={"medico_id": 10}, headers=manager).status_code == 200
    # Sin acceso a la ficha, como si el paciente no existiera.
    client_repo["repo"].s["patients"][1]["created_by"] = 99
    denied = client.post(f"/api/cupones/{code}/asignar-paciente", json={"patient_id": 1}, headers=physician)
    assert denied.status_code == 404
    assert denied.json()["detail"] == "El paciente no existe o no está disponible para tu perfil."
    client_repo["repo"].s["patients"][1]["granted_physicians"] = {10}
    assert client.post(f"/api/cupones/{code}/asignar-paciente", json={"patient_id": 1}, headers=physician).status_code == 200
    assert [c["code"] for c in client.get("/api/cupones", headers=patient).json()] == [code]

    mode = client.post(f"{BASE}/{study_id}/modalidad-pago", json={"mode": "particular"}, headers=patient)
    assert mode.status_code == 200 and mode.json()["status"] == "pendiente_pago"
    paid = client.post(f"{BASE}/{study_id}/pago", json={"coupon_code": code}, headers=patient)
    assert paid.status_code == 410
    detail = client.get(f"{BASE}/{study_id}", headers=patient).json()
    assert detail["status"] == "pendiente_pago" and not detail["operations"]


def test_payment_endpoints_are_patient_only(client):
    study_id = budgeted(client)
    for role in ("physician", "admin", "manager", "bio"):
        assert client.post(f"{BASE}/{study_id}/modalidad-pago", json={"mode": "particular"}, headers=as_user(role)).status_code == 403
        assert client.post(f"{BASE}/{study_id}/pago", headers=as_user(role)).status_code == 403
    assert client.post(f"{BASE}/{study_id}/modalidad-pago", json={"mode": "particular"}, headers=as_user("other_patient")).status_code == 403
    assert client.post(f"{BASE}/{study_id}/modalidad-pago", json={"mode": "trueque"}, headers=as_user("patient")).status_code == 422


def test_insurance_flow_reject_demand_authorize(client):
    study_id = budgeted(client)
    patient, admin = as_user("patient"), as_user("admin")
    assert client.get(f"{BASE}/obras-sociales", headers=patient).json()[0]["id"] == "os-1"
    assert client.get(f"{BASE}/obras-sociales", headers=as_user("physician")).status_code == 403

    response = client.post(f"{BASE}/{study_id}/modalidad-pago", json={"mode": "obra_social", "obra_social_id": "os-1"}, headers=patient)
    assert response.status_code == 200 and response.json()["status"] == "pendiente_autorizacion"
    assert "simulacion" not in response.text

    for role in ("patient", "physician", "manager"):
        assert client.post(f"{BASE}/{study_id}/cobertura/rechazar", json={"motivo": "x"}, headers=as_user(role)).status_code == 403
    assert client.post(f"{BASE}/{study_id}/cobertura/rechazar", json={"motivo": ""}, headers=admin).status_code == 422
    assert client.post(f"{BASE}/{study_id}/cobertura/rechazar", json={"motivo": "Falta orden"}, headers=admin).json()["status"] == "rechazado"

    url = f"{BASE}/{study_id}/cobertura/demanda"
    assert client.post(url, content=PDF, headers={**patient, "Content-Type": "text/plain"}).status_code == 415
    assert client.post(url, content=b"no es pdf", headers={**patient, "Content-Type": "application/pdf"}).status_code == 422
    assert client.post(url, content=b"%PDF" + b"0" * (5 * 1024 * 1024), headers={**patient, "Content-Type": "application/pdf"}).status_code == 413
    assert client.post(url, content=PDF, headers={**as_user("other_patient"), "Content-Type": "application/pdf"}).status_code == 403
    ok = client.post(url, params={"filename": "demanda.pdf"}, content=PDF, headers={**patient, "Content-Type": "application/pdf"})
    assert ok.status_code == 200 and ok.json()["coverage"]["status"] == "demanda_en_curso"

    assert client.post(f"{BASE}/{study_id}/cobertura/autorizar", headers=admin).status_code == 422  # falta porcentaje
    assert client.post(f"{BASE}/{study_id}/cobertura/autorizar", json={"porcentaje": 101}, headers=admin).status_code == 422
    done = client.post(f"{BASE}/{study_id}/cobertura/autorizar", json={"porcentaje": 60}, headers=admin)
    assert done.status_code == 200
    assert done.json()["budget"]["split"] == {"insurer_cents": 30000, "patient_cents": 20000, "estimated": False}
    assert client.post(f"{BASE}/{study_id}/pago", headers=patient).status_code == 410


def test_coupon_endpoints_permissions_and_validation(client):
    manager = as_user("manager")
    assert client.post("/api/cupones/lote", json={"cantidad": 1, "porcentaje_descuento": 10}, headers=as_user("physician")).status_code == 403
    for body in ({"cantidad": 0, "porcentaje_descuento": 10}, {"cantidad": 101, "porcentaje_descuento": 10},
                 {"cantidad": 1, "porcentaje_descuento": 0}, {"cantidad": 1, "porcentaje_descuento": 101}):
        assert client.post("/api/cupones/lote", json=body, headers=manager).status_code == 422
    code = client.post("/api/cupones/lote", json={"cantidad": 1, "porcentaje_descuento": 10}, headers=manager).json()[0]["code"]
    assert client.get("/api/cupones/medicos", headers=manager).json()[0]["id"] == 10
    assert client.get("/api/cupones/medicos", headers=as_user("physician")).status_code == 403
    assert client.post(f"/api/cupones/{code}/asignar-paciente", json={"patient_id": 1}, headers=as_user("physician")).status_code == 403
    assert client.post(f"/api/cupones/{code}/asignar-medico", json={"medico_id": 10}, headers=manager).status_code == 200
    assert client.post(f"/api/cupones/{code}/asignar-medico", json={"medico_id": 11}, headers=manager).status_code == 409
    assert client.post("/api/cupones/9999/asignar-medico", json={"medico_id": 10}, headers=manager).status_code == 404
    assert client.get("/api/cupones", params={"estado": "otro"}, headers=manager).status_code == 422
    assert client.get("/api/cupones", headers=as_user("admin")).status_code == 403


# ---------- EC-14: reanálisis ----------


def test_reanalysis_flow_skips_extraction_and_coupons(client):
    origin_id = create_study(client)
    client_repo["repo"].set_study(origin_id, status=StudyStatus.RESULT_AVAILABLE)
    url = f"{BASE}/{origin_id}/reanalisis"
    body = {"additional_genes": ["EXTRA1"], "include_secondary_findings": True}

    for role in ("admin", "patient", "bio", "manager", "other_physician"):
        assert client.post(url, json=body, headers=as_user(role)).status_code == 403
    assert client.post(url, json={**body, "extra": 1}, headers=as_user("physician")).status_code == 422
    assert client.post(url, json={"additional_genes": ["GLA"]}, headers=as_user("physician")).status_code == 422
    assert client.post(f"{BASE}/999/reanalisis", json=body, headers=as_user("physician")).status_code == 404

    created = client.post(url, json=body, headers=as_user("physician"))
    assert created.status_code == 201, created.text
    study = created.json()
    assert (study["original_study_id"], study["is_reanalysis"]) == (origin_id, True)
    assert client.post(f"{BASE}/{study['id']}/reanalisis", json=body, headers=as_user("physician")).status_code == 409

    budget = client.post(f"{BASE}/{study['id']}/presupuesto", headers=as_user("admin")).json()
    assert (budget["total_cents"], budget["discount_cents"]) == (35000, 15000)
    patient = as_user("patient")
    assert client.post(f"{BASE}/{study['id']}/modalidad-pago", json={"mode": "particular"}, headers=patient).status_code == 200
    assert client.post(f"{BASE}/{study['id']}/pago", json={"coupon_code": "1000"}, headers=patient).status_code == 410
    paid = client.post(f"{BASE}/{study['id']}/pago", headers=patient)
    assert paid.status_code == 410, paid.text

    origin = client.get(f"{BASE}/{origin_id}", headers=as_user("bio")).json()
    assert [item["id"] for item in origin["reanalyses"]] == [study["id"]]


@pytest.mark.parametrize("mode,expected", [("particular", 200), ("obra_social", 503)])
def test_payment_mode_without_unrelated_provider_configuration(client, monkeypatch, mode, expected):
    from app.api import study_dependencies as dependencies

    study_id = budgeted(client)
    app.dependency_overrides.pop(get_study_payment_service)
    app.dependency_overrides[dependencies.get_study_request_repository] = lambda: client_repo["repo"]
    app.dependency_overrides[dependencies.get_study_notifier] = lambda: None

    def missing_key():
        raise RuntimeError("Not configured")

    monkeypatch.setattr(dependencies, "get_obras_sociales_api_key", missing_key)
    monkeypatch.setattr(dependencies, "get_cupones_api_key", missing_key)
    response = client.post(
        f"{BASE}/{study_id}/modalidad-pago",
        json={"mode": mode, "obra_social_id": "os-1" if mode == "obra_social" else None},
        headers=as_user("patient"),
    )
    assert response.status_code == expected, response.text
    detail = client.get(f"{BASE}/{study_id}", headers=as_user("patient")).json()
    assert detail["status"] == ("pendiente_pago" if mode == "particular" else "creado")
    assert not detail["operations"]


def test_insurance_selection_does_not_require_coupons(client, monkeypatch):
    from app.api import study_dependencies as dependencies

    study_id = budgeted(client)
    app.dependency_overrides.pop(get_study_payment_service)
    app.dependency_overrides[dependencies.get_study_request_repository] = lambda: client_repo["repo"]
    app.dependency_overrides[dependencies.get_study_notifier] = lambda: None
    monkeypatch.setattr(dependencies, "ObrasSocialesClient", lambda **kwargs: FakeInsurance())
    monkeypatch.setattr(dependencies, "get_obras_sociales_api_key", lambda: "test-key")
    monkeypatch.setattr(dependencies, "get_obras_sociales_base_url", lambda: "https://insurance.test")

    def missing_key():
        raise RuntimeError("Not configured")

    monkeypatch.setattr(dependencies, "get_cupones_api_key", missing_key)
    response = client.post(
        f"{BASE}/{study_id}/modalidad-pago",
        json={"mode": "obra_social", "obra_social_id": "os-1"},
        headers=as_user("patient"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pendiente_autorizacion"


def test_admin_can_manually_update_study_status(client):
    study_id = create_study(client)
    endpoint = f"{BASE}/{study_id}/estado"

    response = client.patch(endpoint, json={"status": "en_analisis"}, headers=as_user("admin"))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "en_analisis"
    assert client_repo["repo"].get_study(study_id).status == StudyStatus.UNDER_ANALYSIS
    assert client.patch(endpoint, json={"status": "no_existe"}, headers=as_user("admin")).status_code == 422
    assert client.patch(endpoint, json={"status": "pagado"}, headers=as_user("physician")).status_code == 403


def test_admin_can_list_and_change_sample_status(client):
    study_id = create_study(client)
    samples = client_repo["samples"]
    samples.agregar(11, study_id)
    samples.agregar(12, study_id, status="discarded")
    base = f"{BASE}/{study_id}/muestras"

    assert client.get(base, headers=as_user("physician")).status_code == 403
    listed = client.get(base, headers=as_user("admin"))
    assert listed.status_code == 200, listed.text
    assert [(s["id"], s["status"], s["is_current"]) for s in listed.json()] == [
        (11, "ready_for_pickup", True), (12, "discarded", False)]

    url = f"{base}/11/estado"
    assert client.patch(url, json={"status": "received"}, headers=as_user("patient")).status_code == 403
    assert client.patch(url, json={"status": "no_existe"}, headers=as_user("admin")).status_code == 422
    assert client.patch(f"{base}/999/estado", json={"status": "received"}, headers=as_user("admin")).status_code == 404
    assert client.patch(f"{BASE}/999/muestras/11/estado", json={"status": "received"}, headers=as_user("admin")).status_code == 404

    changed = client.patch(url, json={"status": "with_transporter"}, headers=as_user("superadmin"))
    assert changed.status_code == 200, changed.text
    assert changed.json()["status"] == "with_transporter"
    assert samples.samples[11]["events"][-1]["to_status"] == "with_transporter"
    assert samples.samples[11]["events"][-1]["actor_id"] == 21

    # Descartar por esta vía deja la muestra fuera de vigencia (igual que el remuestreo).
    discarded = client.patch(url, json={"status": "discarded"}, headers=as_user("admin"))
    assert discarded.status_code == 200, discarded.text
    assert (discarded.json()["status"], discarded.json()["is_current"]) == ("discarded", False)
