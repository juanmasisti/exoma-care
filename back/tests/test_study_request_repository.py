"""Repositorio SQLAlchemy de solicitudes, pagos y cupones sobre una base SQLite temporal."""

import asyncio
from datetime import datetime

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from study_request_fakes import FakeCoupons, FakeGeneCatalog, FakeInsurance

from app.domain.entities.roles import UserRole
from app.domain.entities.study_request import GeneRef, PathologyRef
from app.domain.entities.user import AuthenticatedUser
from app.domain.interfaces.study_request_repository import DuplicateOperationError
from app.infrastructure.database import (  # noqa: F401
    catalog_models,
    family_models,
    logistics_models,
    models,
    patient_clinical_models,
    study_models,
)
from app.infrastructure.database.models import Paciente, Usuario
from app.infrastructure.database.session import Base
from app.infrastructure.database.study_models import StudyModel
from app.infrastructure.repositories.sqlalchemy_study_request_repository import (
    SqlAlchemyStudyRequestRepository,
)
from app.use_cases.coupons import CouponService
from app.use_cases.study_payments import StudyPaymentService
from app.use_cases.study_request_errors import StudyRequestConflictError
from app.use_cases.study_requests import StudyRequestService


def run(coro):
    return asyncio.run(coro)


def make_user(user_id, role):
    return Usuario(
        id=user_id, username=f"demo{user_id}", role=role, first_name="Demo", last_name=f"Prueba{user_id}",
        phone="000", email=f"demo{user_id}@example.test", password_hash="not-a-real-password",
        specialty="Genética médica" if role is UserRole.TREATING_PHYSICIAN else None,
        license_number="MN-DEMO" if role is UserRole.TREATING_PHYSICIAN else None,
    )


PHYSICIAN = AuthenticatedUser(10, "demo10@example.test", UserRole.TREATING_PHYSICIAN)
ADMIN = AuthenticatedUser(20, "demo20@example.test", UserRole.LAB_ADMINISTRATOR)
PATIENT = AuthenticatedUser(40, "demo40@example.test", UserRole.PATIENT)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'requests.db'}")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [
                make_user(10, UserRole.TREATING_PHYSICIAN),
                make_user(11, UserRole.TREATING_PHYSICIAN),
                make_user(20, UserRole.LAB_ADMINISTRATOR),
                make_user(40, UserRole.PATIENT),
            ]
        )
        session.flush()
        session.add(Paciente(id=1, dni="45000001", nombre="Paciente", apellido="DEMO", usuario_id=40))
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def repo(session):
    return SqlAlchemyStudyRequestRepository(session)


def new_study(repo, genes=(("GLA", "catalogo"),)):
    return repo.create_study(
        patient_id=1,
        physician_id=10,
        include_secondary_findings=False,
        pathologies=[PathologyRef("FABRY", "Enfermedad de Fabry")],
        genes=[GeneRef(symbol, origin) for symbol, origin in genes],
    )


def test_people_lookups(repo):
    assert repo.patient_exists(1) and not repo.patient_exists(2)
    assert repo.patient_id_for_user(40) == 1 and repo.patient_id_for_user(10) is None
    assert repo.patient_full_name(1) == "Paciente DEMO"
    assert repo.physician_exists(10) and not repo.physician_exists(20) and not repo.physician_exists(999)
    assert [p["id"] for p in repo.list_physicians()] == [10, 11]


def test_study_is_created_with_pathologies_and_genes_in_order(repo):
    study = repo.create_study(
        patient_id=1,
        physician_id=10,
        include_secondary_findings=False,
        pathologies=[PathologyRef("FABRY", "Enfermedad de Fabry")],
        genes=[GeneRef("GLA", "catalogo"), GeneRef("BRCA1", "manual")],
        pathology_genes={"FABRY": ["GLA", "BRCA1"]},
    )
    repo.commit()
    loaded = repo.get_study(study.id)
    assert (loaded.status, loaded.physician_id, loaded.patient_id) == ("creado", 10, 1)
    assert [(g.symbol, g.origin) for g in loaded.genes] == [("GLA", "catalogo"), ("BRCA1", "manual")]
    assert [p.code for p in loaded.pathologies] == ["FABRY"]
    from app.infrastructure.database.study_models import StudyPathologyModel

    pathology = repo._session.scalar(
        select(StudyPathologyModel).where(StudyPathologyModel.study_id == study.id)
    )
    assert pathology.genes == ["GLA", "BRCA1"]
    assert loaded.include_secondary_findings is False


def test_study_patient_summary_is_frozen_at_request_time(repo, session):
    from app.infrastructure.database.patient_clinical_models import PatientClinicalRevision
    from app.infrastructure.repositories.sqlalchemy_study_repository import SQLAlchemyStudyRepository

    patient = session.get(Paciente, 1)
    patient.fecha_nacimiento = datetime(1990, 4, 12).date()
    patient.telefono = "111222"
    patient.email = "old@example.test"
    patient.clinical_summary = "Resumen al solicitar."
    patient.suspicion_type = "clinical"
    session.flush()
    session.add(
        PatientClinicalRevision(
            patient_id=patient.id,
            version=patient.version,
            changed_by_physician_id=10,
            changed_at=datetime(2026, 12, 1),
            snapshot={
                "symptoms": [{"id": 1, "name": "Síntoma al solicitar"}],
                "suspicions": [{"pathology_name": "Sospecha inicial"}],
            },
        )
    )
    study = new_study(repo)
    repo.commit()
    study_id = study.id

    patient.telefono = "999888"
    patient.email = "updated@example.test"
    patient.clinical_summary = "Resumen actualizado después."
    session.flush()
    session.add(
        PatientClinicalRevision(
            patient_id=patient.id,
            version=patient.version,
            changed_by_physician_id=10,
            changed_at=datetime(2026, 12, 2),
            snapshot={
                "symptoms": [{"id": 2, "name": "Síntoma posterior"}],
                "suspicions": [{"pathology_name": "Sospecha posterior"}],
            },
        )
    )
    repo.commit()

    summary = SQLAlchemyStudyRepository(session).bioinformatics_study(study_id)
    assert summary["patient"]["telefono"] == "111222"
    assert summary["patient"]["email"] == "old@example.test"
    assert summary["patient"]["clinical_summary"] == "Resumen al solicitar."
    assert summary["patient"]["clinical_revision"]["symptoms"][0]["name"] == "Síntoma al solicitar"
    assert summary["patient"]["clinical_revision"]["suspicions"][0]["pathology_name"] == "Sospecha inicial"
    assert summary["patient"]["physician"]["id"] == 10


def test_database_rejects_duplicate_genes_in_a_study(repo):
    with pytest.raises(IntegrityError):
        new_study(repo, genes=(("GLA", "catalogo"), ("GLA", "manual")))


def test_list_studies_includes_legacy_rows_for_owner_but_not_in_general_lists(repo, session):
    mine = new_study(repo)
    legacy = StudyModel(
        patient_id=1,
        status="resultado_disponible",
        resultado_diagnostico="negativo",
        variantes_detectadas=[],
        hallazgos_secundarios=[],
    )
    session.add(legacy)
    repo.commit()
    session.refresh(legacy)

    assert [s.id for s in repo.list_studies()] == [mine.id]
    assert [s.id for s in repo.list_studies(physician_id=10)] == [mine.id]
    assert repo.list_studies(physician_id=11) == []
    assert [s.id for s in repo.list_studies(patient_id=1)] == [legacy.id, mine.id]
    assert repo.get_bioinformatics_result(legacy.id)["resultado_diagnostico"] == "negativo"


def test_transition_status_is_conditional(repo):
    study = new_study(repo)
    repo.commit()
    assert repo.transition_status(study.id, "creado", "pendiente_pago") is True
    assert repo.transition_status(study.id, "creado", "pagado") is False
    assert repo.get_study(study.id).status == "pendiente_pago"


def test_register_data_reception_is_atomic_and_once(repo):
    study = new_study(repo)
    repo.commit()
    received_at = datetime(2026, 12, 11, 15, 0)
    assert repo.register_data_reception(study.id, user_id=20, received_at=received_at) is False
    assert repo.transition_status(study.id, "creado", "en_viaje_a_corea") is True
    repo.commit()
    assert repo.register_data_reception(study.id, user_id=20, received_at=received_at) is True
    repo.commit()
    loaded = repo.get_study(study.id)
    assert loaded.status == "en_area_bioinformatica"
    assert (loaded.data_received_at, loaded.data_received_by_user_id) == (received_at, 20)
    # Segunda recepción (otro usuario y otra fecha): no pisa el registro ni el estado.
    assert repo.register_data_reception(study.id, user_id=21, received_at=datetime(2026, 12, 12, 15, 0)) is False
    repo.commit()
    loaded = repo.get_study(study.id)
    assert (loaded.status, loaded.data_received_at, loaded.data_received_by_user_id) == (
        "en_area_bioinformatica", received_at, 20)


def test_budget_and_updates(repo):
    study = new_study(repo)
    budget = repo.create_budget(
        study_id=study.id, gene_count=1, base_cents=50000, extra_genes=0, extra_cents=0,
        total_cents=50000, currency="USD", issued_by_user_id=20,
    )
    repo.update_budget(budget.id, payment_mode="obra_social", coverage_percent=40.0, insurer_cents=20000, patient_cents=30000)
    repo.commit()
    loaded = repo.get_budget(study.id)
    assert (loaded.payment_mode, loaded.coverage_percent, loaded.insurer_cents, loaded.patient_cents) == ("obra_social", 40.0, 20000, 30000)
    with pytest.raises(ValueError):
        repo.update_budget(budget.id, total_cents=1)
    with pytest.raises(IntegrityError):  # un solo presupuesto por estudio
        repo.create_budget(
            study_id=study.id, gene_count=1, base_cents=1, extra_genes=0, extra_cents=0,
            total_cents=1, currency="USD", issued_by_user_id=20,
        )


def test_operation_uniqueness_and_rollback(repo):
    study = new_study(repo)
    budget = repo.create_budget(
        study_id=study.id, gene_count=1, base_cents=50000, extra_genes=0, extra_cents=0,
        total_cents=50000, currency="USD", issued_by_user_id=20,
    )
    repo.commit()
    args = dict(study_id=study.id, budget_id=budget.id, patient_id=1, op_type="cobro_paciente",
                status="registrando", amount_cents=50000, currency="USD")
    operation_id = repo.register_operation(**args)
    with pytest.raises(DuplicateOperationError):
        repo.register_operation(**args)
    repo.rollback()
    assert repo.list_operations(study.id) == []  # nada se había confirmado

    operation_id = repo.register_operation(**args)
    repo.commit()
    repo.update_operation(operation_id, status="registrada")
    repo.commit()
    assert repo.list_operations(study.id)[0]["status"] == "registrada"
    with pytest.raises(DuplicateOperationError):
        repo.register_operation(**args)
    repo.rollback()
    repo.delete_operation(operation_id)
    repo.commit()
    assert repo.list_operations(study.id) == []


def test_coupon_state_machine_is_atomic(repo):
    repo.add_coupons([("1111", 15.0)])
    repo.commit()
    assert repo.get_coupon("1111").status == "disponible"
    assert repo.assign_coupon_to_patient("1111", 10, 1) is False  # todavía no es del médico
    assert repo.assign_coupon_to_medico("1111", 10) is True
    assert repo.assign_coupon_to_medico("1111", 11) is False
    assert repo.assign_coupon_to_patient("1111", 11, 1) is False  # otro médico
    assert repo.assign_coupon_to_patient("1111", 10, 1) is True
    assert repo.claim_coupon("1111", 2) is False  # otro paciente
    assert repo.claim_coupon("1111", 1) is True
    assert repo.claim_coupon("1111", 1) is False  # solo gana un pedido
    assert repo.release_coupon("1111", 1) is True
    assert repo.claim_coupon("1111", 1) is True
    assert repo.mark_coupon_used("1111", None) is True
    assert repo.mark_coupon_used("1111", None) is False
    repo.commit()
    used = repo.get_coupon("1111")
    assert (used.status, used.medico_id, used.patient_id, used.percentage) == ("usado", 10, 1, 15.0)
    assert [c.code for c in repo.list_coupons(status="usado", medico_id=10, patient_id=1)] == ["1111"]
    assert repo.list_coupons(status="disponible") == []


def test_end_to_end_with_real_repository_persists_each_stage(engine):
    gateway = FakeCoupons()
    with Session(engine, expire_on_commit=False) as s:
        repo = SqlAlchemyStudyRequestRepository(s)
        requests = StudyRequestService(repo, FakeGeneCatalog())
        payments = StudyPaymentService(repo, FakeInsurance(), gateway)
        coupons = CouponService(repo, gateway, "G-TEST")

        study_id = run(requests.crear(physician_id=10, patient_id=1, pathology_codes=["FABRY"], additional_genes=["BRCA1"]))["id"]
        requests.emitir_presupuesto(study_id, ADMIN)
        run(payments.elegir_modalidad(study_id, PATIENT, "obra_social", "os-1"))
        run(payments.autorizar_cobertura(study_id, ADMIN))
        code = run(coupons.generar_lote(1, 20))[0]["code"]
        run(coupons.asignar_a_medico(code, 10))
        run(coupons.asignar_a_paciente(code, PHYSICIAN, 1))
        detail = run(payments.pagar(study_id, PATIENT, code))
        assert detail["status"] == "autorizado"

        with pytest.raises(StudyRequestConflictError):
            run(payments.pagar(study_id, PATIENT))

    with Session(engine) as fresh:  # lo confirmado sobrevive a la sesión
        repo = SqlAlchemyStudyRequestRepository(fresh)
        assert repo.get_study(study_id).status == "autorizado"
        operations = {op["type"]: op for op in repo.list_operations(study_id)}
        assert operations["cobertura_obra_social"]["amount_cents"] == 20000
        assert operations["cobro_paciente"]["amount_cents"] == 24000
        assert operations["cobro_paciente"]["discount_cents"] == 6000
        assert repo.get_coupon(code).status == "usado"
        coverage = repo.get_coverage_request(study_id)
        assert coverage.status == "autorizada" and coverage.authorize_url.endswith("/autorizar")


# ---------- EC-14: reanálisis ----------


def test_reanalysis_link_discount_and_recipients(repo, session):
    origin = new_study(repo)
    repo.commit()
    child = repo.create_study(
        patient_id=1,
        physician_id=10,
        include_secondary_findings=True,
        pathologies=[],
        genes=[GeneRef("BRCA1", "manual")],
        original_study_id=origin.id,
    )
    repo.commit()
    loaded = repo.get_study(child.id)
    assert loaded.original_study_id == origin.id and loaded.is_reanalysis
    assert repo.get_study(origin.id).original_study_id is None
    assert [item.id for item in repo.list_reanalyses(origin.id)] == [child.id]
    assert repo.list_reanalyses(child.id) == []

    budget = repo.create_budget(
        study_id=child.id, gene_count=1, base_cents=50000, extra_genes=0, extra_cents=0,
        total_cents=35000, currency="USD", issued_by_user_id=20, discount_cents=15000,
    )
    repo.commit()
    assert (budget.total_cents, repo.get_budget(child.id).discount_cents) == (35000, 15000)

    # Mails: el de la cuenta del paciente gana sobre el de la ficha.
    assert repo.patient_email(1) == "demo40@example.test"
    session.add(make_user(50, UserRole.BIOINFORMATICIAN))
    session.add(Paciente(id=2, dni="45000002", nombre="Sin", apellido="Cuenta", email="ficha@example.test",
                         created_by_physician_id=11))
    session.commit()
    assert repo.patient_email(2) == "ficha@example.test"
    assert repo.patient_email(99) is None
    assert repo.patient_physician_id(2) == 11
    assert repo.user_email(10) == "demo10@example.test"
    assert repo.emails_for_role(UserRole.BIOINFORMATICIAN) == ["demo50@example.test"]
    assert repo.emails_for_role(UserRole.LAB_ADMINISTRATOR) == ["demo20@example.test"]
