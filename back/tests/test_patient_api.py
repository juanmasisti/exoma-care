import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_apigen_client, get_database_session, get_enviar_notificacion_use_case
from app.domain.entities.study import StudyStatus
from app.infrastructure.database.study_models import StudyGeneModel, StudyModel
from app.infrastructure.external_services.errors import ExternalServiceError
from study_request_fakes import FakeGeneCatalog
from app.infrastructure.database.models import Paciente, Usuario
from app.infrastructure.database.patient_clinical_models import PatientPhysicianAccess
from app.infrastructure.database.catalog_models import PathologyModel, SymptomModel
from app.infrastructure.database.security import hash_password
from app.infrastructure.database.session import Base
from app.main import app

TEST_HASH = hash_password("patient-api-test-password")


class FakeNotifications:
    def __init__(self):
        self.messages = []

    async def execute(self, notification):
        self.messages.append(notification)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "patient-api-test-secret-at-least-32-bytes")
    engine = create_engine(f"sqlite:///{tmp_path / 'api-patients.db'}", connect_args={"check_same_thread": False})
    event.listen(engine,"connect",lambda conn,_:conn.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for identifier, role in enumerate(["treating_physician","treating_physician","medical_manager","patient"],1):
            session.add(Usuario(id=identifier,username=f"demo{identifier}",role=role,first_name="Demo",last_name="Prueba",phone="000",email=f"demo{identifier}@example.test",password_hash=TEST_HASH))
        session.add_all([SymptomModel(id=i,code=f"DEMO-{i}",label=f"Síntoma {i}",code_system="DEMO") for i in range(1,7)])
        session.flush()
        session.add_all([PathologyModel(id=1,name="Prueba A",normalized_name="prueba a",cardinal_symptom_id=1,secondary_symptoms=[session.get(SymptomModel,2),session.get(SymptomModel,3)]),
                         PathologyModel(id=2,name="Prueba B",normalized_name="prueba b",cardinal_symptom_id=4,secondary_symptoms=[session.get(SymptomModel,5),session.get(SymptomModel,6)])])
        session.commit()
    def database_session():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_database_session]=database_session
    notifications = FakeNotifications()
    app.dependency_overrides[get_enviar_notificacion_use_case] = lambda: notifications
    genes = FakeGeneCatalog()
    app.dependency_overrides[get_apigen_client] = lambda: genes
    try:
        with TestClient(app) as http:
            http.notifications = notifications
            http.genes = genes
            yield http,engine
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def login(http,identifier=1):
    result=http.post("/api/auth/login",json={"email":f"demo{identifier}@example.test","password":"patient-api-test-password"})
    assert result.status_code==200
    return {"Authorization":"Bearer "+result.json()["access_token"]}


def payload():
    return {"dni":"45.000.111","first_name":" Ana ","last_name":"Prueba","birth_date":"1990-01-01","phone":"000", "email":"ana@example.test","clinical_summary":"Resumen ficticio", "suspicion_type":"clinical","family_history":"","pathology_ids":[1],"symptom_ids":[1]}


def grant(engine, patient_id, physician_id):
    """Permiso del paciente a otro médico, cargado directo (el circuito del paciente se prueba aparte)."""
    with Session(engine) as session:
        session.add(PatientPhysicianAccess(patient_id=patient_id, physician_id=physician_id,
                                           granted_at=datetime.now(timezone.utc)))
        session.commit()


def link_patient_account(engine, patient_id, user_id=4):
    with Session(engine) as session:
        session.get(Paciente, patient_id).usuario_id = user_id
        session.commit()


def test_real_login_create_shared_read_update_history_and_stale_edit(client):
    http,engine=client
    doctor1,doctor2=login(http),login(http,2)
    response=http.post("/api/patients",headers=doctor1,json=payload())
    assert response.status_code==201,response.text
    patient=response.json()
    assert patient["dni"]=="45000111" and patient["first_name"]=="Ana"
    assert patient["access_status"]=="linked" and patient["version"]==1
    identifier=patient["id"]
    grant(engine, identifier, 2)  # el paciente le dio acceso al médico 2
    listed=http.get("/api/patients",headers=doctor2).json()
    assert listed["total"]==1 and listed["items"][0]["id"]==identifier
    assert "clinical_summary" not in listed["items"][0]
    assert http.get(f"/api/patients/{identifier}",headers=doctor2).status_code==200
    update={**payload(),"version":1,"clinical_summary":"Resumen actualizado por otro médico"}
    changed=http.put(f"/api/patients/{identifier}",headers=doctor2,json=update)
    assert changed.status_code==200,changed.text
    assert changed.json()["version"]==2 and changed.json()["created_by_physician_id"]==1
    assert http.put(f"/api/patients/{identifier}",headers=doctor1,json=update).status_code==409
    history=http.get(f"/api/patients/{identifier}/history",headers=doctor1).json()
    assert [r["version"] for r in history]==[2,1]
    assert history[0]["changed_by_physician_id"]==2
    assert history[1]["snapshot"]["patient_data"]["clinical_summary"]=="Resumen ficticio"


def test_a_physician_without_access_does_not_see_or_edit_the_clinical_record(client):
    http,engine=client
    doctor1,doctor2=login(http),login(http,2)
    identifier=http.post("/api/patients",headers=doctor1,json=payload()).json()["id"]
    assert http.get("/api/patients",headers=doctor2).json()["total"]==0
    assert http.get("/api/patients",headers=doctor1).json()["total"]==1
    update={**payload(),"version":1,"clinical_summary":"Cambio sin permiso"}
    for response in (http.get(f"/api/patients/{identifier}",headers=doctor2),
                     http.get(f"/api/patients/{identifier}/history",headers=doctor2),
                     http.put(f"/api/patients/{identifier}",headers=doctor2,json=update),
                     http.get(f"/api/patients/{identifier}/family",headers=doctor2),
                     http.get(f"/api/patients/{identifier}/familiogram",headers=doctor2),
                     http.post("/api/solicitudes-estudio",headers=doctor2,json=initial_study(patient_id=identifier))):
        assert response.status_code==404,response.text
        assert response.json()["detail"]=="El paciente no existe o no está disponible para tu perfil."
    # El mismo 404 que un paciente inexistente: no revela si existe.
    assert http.get("/api/patients/999",headers=doctor2).json()["detail"]==http.get(f"/api/patients/{identifier}",headers=doctor2).json()["detail"]
    current=http.get(f"/api/patients/{identifier}",headers=doctor1).json()
    assert current["version"]==1 and current["clinical_summary"]=="Resumen ficticio"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(StudyModel))==0


def test_a_physician_with_access_requests_a_study_like_the_creator(client):
    http,engine=client
    identifier=http.post("/api/patients",headers=login(http),json=payload()).json()["id"]
    grant(engine, identifier, 2)
    response=http.post("/api/solicitudes-estudio",headers=login(http,2),json=initial_study(patient_id=identifier))
    assert response.status_code==201,response.text
    with Session(engine) as session:
        assert session.scalars(select(StudyModel.physician_id)).one()==2


def test_patients_without_a_registered_creator_stay_visible_until_the_patient_chooses(client):
    http,engine=client
    doctor1,doctor2=login(http),login(http,2)
    identifier=http.post("/api/patients",headers=doctor1,json=payload()).json()["id"]
    with Session(engine) as session:
        session.get(Paciente, identifier).created_by_physician_id=None
        session.commit()
    assert http.get(f"/api/patients/{identifier}",headers=doctor2).status_code==200
    assert http.get("/api/patients",headers=doctor2).json()["total"]==1
    link_patient_account(engine, identifier)
    patient=login(http,4)
    assert [item["access"] for item in http.get("/api/paciente/medicos",headers=patient).json()]==["open","open"]
    # Al elegir un médico, la ficha deja de estar abierta: solo accede el elegido.
    assert http.put("/api/paciente/medicos/2",headers=patient).status_code==204
    assert [item["access"] for item in http.get("/api/paciente/medicos",headers=patient).json()]==["none","granted"]
    assert http.get(f"/api/patients/{identifier}",headers=doctor2).status_code==200
    assert http.get(f"/api/patients/{identifier}",headers=doctor1).status_code==404
    assert http.delete("/api/paciente/medicos/2",headers=patient).status_code==204
    assert http.get(f"/api/patients/{identifier}",headers=doctor1).status_code==200


def test_patient_lists_physicians_and_grants_and_revokes_access(client):
    http,engine=client
    doctor1,doctor2=login(http),login(http,2)
    identifier=http.post("/api/patients",headers=doctor1,json=payload()).json()["id"]
    link_patient_account(engine, identifier)
    patient=login(http,4)
    listed=http.get("/api/paciente/medicos",headers=patient)
    assert listed.status_code==200
    assert [(item["id"],item["access"]) for item in listed.json()]==[(1,"creator"),(2,"none")]  # solo médicos
    assert http.put("/api/paciente/medicos/2",headers=patient).status_code==204
    assert http.put("/api/paciente/medicos/2",headers=patient).status_code==204  # repetir no duplica
    assert [item["access"] for item in http.get("/api/paciente/medicos",headers=patient).json()]==["creator","granted"]
    assert http.get(f"/api/patients/{identifier}",headers=doctor2).status_code==200
    assert http.delete("/api/paciente/medicos/2",headers=patient).status_code==204
    assert http.get(f"/api/patients/{identifier}",headers=doctor2).status_code==404
    revoke_creator=http.delete("/api/paciente/medicos/1",headers=patient)
    assert revoke_creator.status_code==409
    assert revoke_creator.json()["detail"]=="No podés quitarle el acceso al médico que te dio de alta."
    assert http.get(f"/api/patients/{identifier}",headers=doctor1).status_code==200
    assert http.put("/api/paciente/medicos/3",headers=patient).status_code==404  # el gerente no es médico tratante
    assert http.put("/api/paciente/medicos/999",headers=patient).status_code==404
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PatientPhysicianAccess))==0


def test_only_a_patient_with_a_clinical_record_manages_access(client):
    http,_=client
    assert http.get("/api/paciente/medicos").status_code==401
    assert http.get("/api/paciente/medicos",headers=login(http)).status_code==403
    without_record=http.get("/api/paciente/medicos",headers=login(http,4))
    assert without_record.status_code==404
    assert without_record.json()["detail"]=="Tu cuenta no tiene una ficha de paciente asociada."


def test_preview_and_invalid_multiple_selection_do_not_persist(client):
    http,engine=client
    headers=login(http)
    invalid={**payload(),"pathology_ids":[1,2]}
    preview=http.post("/api/patients/validate",headers=headers,json=invalid)
    assert preview.status_code==200
    assert preview.json()["valid"] is False
    assert [r["valid"] for r in preview.json()["results"]]==[True,False]
    refused=http.post("/api/patients",headers=headers,json=invalid)
    assert refused.status_code==422
    assert refused.json()["detail"]["results"][1]["criterion"]=="insufficient_symptoms"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Paciente))==0
        assert session.scalar(select(func.count()).select_from(Usuario))==4


def test_family_with_history_and_no_symptoms_is_accepted(client):
    http,_=client
    headers=login(http)
    body={**payload(),"suspicion_type":"family","family_history":"Antecedente documentado de demostración", "symptom_ids":[],"pathology_ids":[1,2]}
    result=http.post("/api/patients",headers=headers,json=body)
    assert result.status_code==201,result.text
    assert all(r["criterion"]=="family_history" for r in result.json()["suspicions"])


def test_new_patient_must_change_emailed_password_before_using_portal(client):
    http, _ = client
    created = http.post("/api/patients", headers=login(http), json=payload())
    assert created.status_code == 201, created.text
    assert created.json()["access_status"] == "linked"

    notification = http.notifications.messages[0]
    assert notification.destinatarios == ["ana@example.test"]
    assert "Usuario: ana@example.test" in notification.mensaje
    temporary_password = re.search(
        r"Contraseña temporal: ([^\r\n]+)", notification.mensaje
    ).group(1)

    initial_login = http.post(
        "/api/auth/login",
        json={"email": "ana@example.test", "password": temporary_password},
    )
    assert initial_login.status_code == 200
    assert initial_login.json()["must_change_password"] is True
    assert initial_login.json()["redirect_to"] == "/cambiar-contrasena"
    initial_headers = {"Authorization": f"Bearer {initial_login.json()['access_token']}"}

    blocked = http.get("/api/patients", headers=initial_headers)
    assert blocked.status_code == 403
    assert "cambiar tu contraseña" in blocked.json()["detail"]
    weak_password = http.post(
        "/api/auth/change-password",
        headers=initial_headers,
        json={"new_password": "cortita"},
    )
    assert weak_password.status_code == 422
    oversized_password = http.post(
        "/api/auth/change-password",
        headers=initial_headers,
        json={"new_password": "Abc123" + "x" * 123},
    )
    assert oversized_password.status_code == 422

    changed = http.post(
        "/api/auth/change-password",
        headers=initial_headers,
        json={"new_password": "NuevaClaveSegura42"},
    )
    assert changed.status_code == 204

    temporary_login = http.post(
        "/api/auth/login",
        json={"email": "ana@example.test", "password": temporary_password},
    )
    assert temporary_login.status_code == 401
    final_login = http.post(
        "/api/auth/login",
        json={"email": "ana@example.test", "password": "NuevaClaveSegura42"},
    )
    assert final_login.status_code == 200
    assert final_login.json()["must_change_password"] is False


@pytest.mark.parametrize("patch", [{"birth_date":(date.today()+timedelta(days=1)).isoformat()},
    {"email":"invalido"},{"clinical_summary":" "},{"pathology_ids":[]},{"pathology_ids":[999]},
    {"symptom_ids":[999]},{"suspicion_type":"family","family_history":""},
    {"created_by_physician_id":2},{"first_name":" "}])
def test_invalid_or_forged_fields_are_rejected(client,patch):
    http,engine=client
    assert http.post("/api/patients",headers=login(http),json={**payload(),**patch}).status_code==422
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Paciente))==0


def test_dni_conflict_and_pagination_validation(client):
    http,_=client
    headers=login(http)
    assert http.post("/api/patients",headers=headers,json=payload()).status_code==201
    assert http.post("/api/patients",headers=headers,json={**payload(),"dni":"45000111"}).status_code==409
    assert http.get("/api/patients?q=45.000.111",headers=headers).json()["total"]==1
    assert http.get("/api/patients?q=Ausente",headers=headers).json()["total"]==0
    assert http.get("/api/patients?limit=101",headers=headers).status_code==422
    assert http.get("/api/patients?offset=-1",headers=headers).status_code==422
    assert http.get("/api/patients/999",headers=headers).status_code==404


def test_patient_data_is_not_available_to_manager_patient_or_anonymous(client):
    http,_=client
    assert http.get("/api/patients").status_code==401
    patient=http.post("/api/patients",headers=login(http),json=payload()).json()
    for identifier in (3,4):
        headers=login(http,identifier)
        assert http.get("/api/patients",headers=headers).status_code==403
        assert http.get(f"/api/patients/{patient['id']}",headers=headers).status_code==403
        assert http.get(f"/api/patients/{patient['id']}/history",headers=headers).status_code==403
        assert http.post("/api/patients",headers=headers,json=payload()).status_code==403


def initial_study(**fields):
    return {"pathology_codes": ["FABRY"], "additional_genes": ["EXTRA1"], "include_secondary_findings": True, **fields}


def counts(engine):
    with Session(engine) as session:
        return (session.scalar(select(func.count()).select_from(Paciente)),
                session.scalar(select(func.count()).select_from(Usuario).where(Usuario.email == "ana@example.test")),
                session.scalar(select(func.count()).select_from(StudyModel)))


def test_create_without_initial_study_keeps_current_behavior(client):
    http, engine = client
    response = http.post("/api/patients", json=payload(), headers=login(http))
    assert response.status_code == 201
    assert response.json()["initial_study_id"] is None
    assert counts(engine) == (1, 1, 0)
    assert http.genes.gene_lookups == []


def test_create_with_initial_study_creates_patient_account_and_study(client):
    http, engine = client
    response = http.post("/api/patients", json={**payload(), "initial_study": initial_study()}, headers=login(http))
    assert response.status_code == 201, response.text
    study_id = response.json()["initial_study_id"]
    assert study_id is not None
    with Session(engine) as session:
        study = session.get(StudyModel, study_id)
        assert study.status == StudyStatus.CREATED
        assert study.patient_id == response.json()["id"]
        assert study.physician_id == 1
        assert study.include_secondary_findings is True
        genes = set(session.scalars(select(StudyGeneModel.symbol).where(StudyGeneModel.study_id == study_id)))
    assert genes == {"GLA", "EXTRA1"}
    assert len(http.notifications.messages) == 1


def test_initial_study_with_unknown_pathology_saves_nothing(client):
    http, engine = client
    response = http.post("/api/patients", json={**payload(), "initial_study": initial_study(pathology_codes=["NO-EXISTE"])}, headers=login(http))
    assert response.status_code == 422
    assert "no existe en el catálogo" in response.json()["detail"]
    assert counts(engine) == (0, 0, 0)
    assert http.notifications.messages == []


def test_initial_study_apigen_failure_saves_nothing(client):
    http, engine = client
    async def down(grupo_id):
        raise ExternalServiceError("Apigen", "Apigen no responde.", 503)
    http.genes.listar_patologias_grupo = down
    response = http.post("/api/patients", json={**payload(), "initial_study": initial_study()}, headers=login(http))
    assert response.status_code == 503
    assert counts(engine) == (0, 0, 0)
    assert http.notifications.messages == []


def test_duplicate_dni_with_initial_study_creates_no_study(client):
    http, engine = client
    headers = login(http)
    assert http.post("/api/patients", json=payload(), headers=headers).status_code == 201
    other = {**payload(), "email": "otra@example.test", "initial_study": initial_study()}
    response = http.post("/api/patients", json=other, headers=headers)
    assert response.status_code == 409
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(StudyModel)) == 0
        assert session.scalar(select(func.count()).select_from(Paciente)) == 1


def test_update_rejects_initial_study(client):
    http, _ = client
    headers = login(http)
    created = http.post("/api/patients", json=payload(), headers=headers).json()
    body = {**payload(), "version": created["version"], "initial_study": initial_study()}
    assert http.put(f"/api/patients/{created['id']}", json=body, headers=headers).status_code == 422


def email_down(http):
    async def fail(_notification):
        raise ExternalServiceError("Notificaciones", "No responde.", 503)
    http.notifications.execute = fail


def test_email_failure_saves_nothing_and_the_alta_can_be_retried(client):
    http, engine = client
    headers = login(http)
    original = http.notifications.execute
    email_down(http)
    body = {**payload(), "initial_study": initial_study()}
    response = http.post("/api/patients", json=body, headers=headers)
    assert response.status_code == 503
    assert response.json()["detail"] == "No se pudo enviar el correo de acceso. No se guardó el paciente; probá de nuevo."
    assert counts(engine) == (0, 0, 0)
    http.notifications.execute = original
    retry = http.post("/api/patients", json=body, headers=headers)
    assert retry.status_code == 201, retry.text
    assert counts(engine) == (1, 1, 1)
    assert len(http.notifications.messages) == 1


def test_email_failure_without_initial_study_saves_nothing(client):
    http, engine = client
    email_down(http)
    assert http.post("/api/patients", json=payload(), headers=login(http)).status_code == 503
    assert counts(engine) == (0, 0, 0)


def test_credentials_email_key_is_unique_per_alta(client):
    # Doble resguardo: desde la 0026 el id de un paciente borrado no se reutiliza, y además la clave lleva un token por alta.
    http, engine = client
    headers = login(http)
    first = http.post("/api/patients", json=payload(), headers=headers).json()
    with engine.begin() as connection:
        user_id = connection.exec_driver_sql("SELECT usuario_id FROM patients WHERE id = ?", (first["id"],)).scalar()
        for table in ("patient_pathologies", "patient_symptoms", "patient_clinical_revisions"):
            connection.exec_driver_sql(f"DELETE FROM {table} WHERE patient_id = ?", (first["id"],))
        connection.exec_driver_sql("DELETE FROM patients WHERE id = ?", (first["id"],))
        connection.exec_driver_sql("DELETE FROM users WHERE id = ?", (user_id,))
    second = http.post("/api/patients", json=payload(), headers=headers).json()
    assert second["id"] > first["id"]
    keys = [message.idempotency_key for message in http.notifications.messages]
    assert len(keys) == 2 and keys[0] != keys[1]
    assert keys[0].startswith(f"patient-{first['id']}-initial-credentials-")
    assert keys[1].startswith(f"patient-{second['id']}-initial-credentials-")


def test_create_without_initial_study_does_not_need_apigen_configured(client, monkeypatch):
    http, engine = client
    import app.api.dependencies as dependencies
    def unconfigured():
        raise RuntimeError("Falta APIGEN_API_KEY")
    monkeypatch.setattr(dependencies, "get_apigen_api_key", unconfigured)
    app.dependency_overrides.pop(get_apigen_client, None)
    response = http.post("/api/patients", json=payload(), headers=login(http))
    assert response.status_code == 201, response.text
    assert counts(engine) == (1, 1, 0)
