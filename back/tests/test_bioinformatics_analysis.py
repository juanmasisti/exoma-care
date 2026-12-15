import asyncio
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.domain.entities.roles import UserRole
from app.infrastructure.database.models import Paciente, Usuario
from app.infrastructure.database.session import Base
from app.infrastructure.database.catalog_models import PathologyModel, SymptomModel
from app.infrastructure.database.study_models import (
    StudyGeneModel,
    StudyModel,
    StudyPathologyModel,
)
from app.infrastructure.external_services.apigen_client import ApigenClient
from app.infrastructure.external_services.errors import ExternalServiceError
from app.infrastructure.external_services.notification_client import NotificationClient
from app.infrastructure.external_services.list_cache import TTLListCache
from app.infrastructure.repositories.sqlalchemy_study_repository import (
    SQLAlchemyStudyRepository,
)
from app.use_cases.analisis_bioinformatico import (
    ProcesarAnalisisUseCase,
    StudyStateConflictError,
)
from app.use_cases.bioinformatics import (
    BioinformaticsStudyConflictError,
    BuscarVariantesApigenUseCase,
)


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'bioinformatics.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


def create_study(factory, status="en_area_bioinformatica"):
    with factory.begin() as session:
        analyst = Usuario(
            username="bioinformatician",
            role=UserRole.BIOINFORMATICIAN,
            first_name="Bio",
            last_name="Informatician",
            phone="000",
            email="bio@example.test",
            password_hash="test-hash",
        )
        patient = Paciente(
            dni="DEMO-1",
            nombre="Paciente",
            apellido="Demo",
            email="patient@example.test",
        )
        session.add_all([analyst, patient])
        session.flush()
        study = StudyModel(patient_id=patient.id, status=status)
        session.add(study)
        session.flush()
        return study.id, analyst.id


def test_study_claim_is_exclusive_and_persisted(factory):
    study_id, analyst_id = create_study(factory)
    with factory() as first, factory() as second:
        first_repository = SQLAlchemyStudyRepository(first)
        second_repository = SQLAlchemyStudyRepository(second)

        assert first_repository.claim_analysis(study_id, analyst_id)
        assert not second_repository.claim_analysis(study_id, analyst_id)

    with factory() as session:
        study = session.get(StudyModel, study_id)
        assert study.status == "en_analisis"
        assert study.analyst_id == analyst_id


def test_repository_lists_studies_and_persists_bioinformatics_result(factory):
    from datetime import date

    study_id, analyst_id = create_study(factory)
    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.list_bioinformatics_studies()[0]["id"] == study_id
        assert repository.start_analysis(study_id, analyst_id)
        assert repository.save_bioinformatics_result(
            study_id,
            analyst_id,
            [{"gen": "BRCA1", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}],
            "positivo",
            [{"gen": "ACMG1"}],
            date(2027, 11, 14),
            "BRCA1",
            "Observación de prueba.",
        )

    with factory() as session:
        study = session.get(StudyModel, study_id)
        assert study.status == "resultado_disponible"
        assert study.resultado_diagnostico == "positivo"
        assert study.fecha_reevaluacion == date(2027, 11, 14)
        assert study.variantes_detectadas[0]["gen"] == "BRCA1"
        assert study.hallazgos_secundarios == [{"gen": "ACMG1"}]
        assert study.codigo_patologia == "BRCA1"
        assert repository.bioinformatics_study(study_id)["results"][0]["observaciones"] == "Observación de prueba."


def test_repository_marks_urgent_pompe_using_patient_snapshot_and_study_date(factory):
    from datetime import date

    study_id, _ = create_study(factory)
    with factory.begin() as session:
        study = session.get(StudyModel, study_id)
        study.created_at = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
        study.patient_snapshot = {"fecha_nacimiento": "2026-01-01"}
        session.add(StudyPathologyModel(
            study_id=study_id,
            code="POMPE",
            name="Enfermedad de Pompe",
            genes=["GAA"],
        ))

    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.bioinformatics_study(study_id)["pompe_urgent"] is True


def test_repository_lists_urgent_pompe_before_older_regular_studies(factory):
    regular_id, _ = create_study(factory)
    with factory.begin() as session:
        regular = session.get(StudyModel, regular_id)
        regular.created_at = datetime(2026, 2, 1, 12, tzinfo=timezone.utc)
        regular.patient_snapshot = {"fecha_nacimiento": "2025-01-01"}
        session.add(StudyPathologyModel(
            study_id=regular_id,
            code="FABRY",
            name="Enfermedad de Fabry",
            genes=["GLA"],
        ))
        urgent_patient = Paciente(
            dni="DEMO-URGENT",
            nombre="Paciente",
            apellido="Pompe",
            email="urgent@example.test",
        )
        session.add(urgent_patient)
        session.flush()
        urgent = StudyModel(
            patient_id=urgent_patient.id,
            status="en_area_bioinformatica",
            created_at=datetime(2026, 3, 1, 12, tzinfo=timezone.utc),
            patient_snapshot={"fecha_nacimiento": "2026-01-01"},
        )
        session.add(urgent)
        session.flush()
        urgent_id = urgent.id
        session.add(StudyPathologyModel(
            study_id=urgent_id,
            code="POMPE",
            name="Enfermedad de Pompe",
            genes=["GAA"],
        ))

    with factory() as session:
        studies = SQLAlchemyStudyRepository(session).list_bioinformatics_studies()
        assert [study["id"] for study in studies] == [urgent_id, regular_id]
        assert studies[0]["pompe_urgent"] is True


def test_repository_does_not_mark_nonurgent_or_nonpompe_studies(factory):
    from datetime import date

    study_id, _ = create_study(factory)
    with factory.begin() as session:
        study = session.get(StudyModel, study_id)
        study.created_at = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
        study.patient_snapshot = {"fecha_nacimiento": "2026-01-01"}
        session.add(StudyPathologyModel(
            study_id=study_id,
            code="FABRY",
            name="Enfermedad de Fabry",
            genes=["GLA"],
        ))

    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.bioinformatics_study(study_id)["pompe_urgent"] is False


def test_repository_saves_observations_per_pathology(factory):
    study_id, analyst_id = create_study(factory, status="en_analisis")
    with factory.begin() as session:
        study = session.get(StudyModel, study_id)
        study.analyst_id = analyst_id
        session.add(StudyPathologyModel(
            study_id=study_id,
            code="POMPE",
            name="Enfermedad de Pompe",
            genes=["GAA"],
        ))

    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.save_pathology_result(
            study_id,
            analyst_id,
            [{"gen": "GAA", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}],
            "positivo",
            [],
            None,
            "POMPE",
            True,
            "Observación específica de Pompe.",
        )
        result = repository.bioinformatics_study(study_id)
        assert result["results"][0]["observaciones"] == "Observación específica de Pompe."
        assert result["pathologies"][0]["genes"] == ["GAA"]
        assert repository.genes_for_pathology(study_id, "POMPE") == ["GAA"]


def test_repository_persists_gene_progress_until_pathology_is_completed(factory):
    study_id, analyst_id = create_study(factory, status="en_analisis")
    with factory.begin() as session:
        study = session.get(StudyModel, study_id)
        study.analyst_id = analyst_id
        session.add(StudyPathologyModel(
            study_id=study_id,
            code="POMPE",
            name="Enfermedad de Pompe",
            genes=["GAA", "GBA"],
        ))

    variant = {"gen": "GAA", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}
    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.save_pathology_gene_progress(
            study_id, analyst_id, "POMPE", "GAA", [variant], "Nota de análisis"
        )
        partial = repository.bioinformatics_study(study_id)
        assert partial["analysis_progress"]["pompe"]["genes_completed"] == ["GAA"]

    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        partial = repository.bioinformatics_study(study_id)
        assert partial["status"] == "en_analisis"
        assert partial["results"] == []
        assert partial["analysis_progress"]["pompe"]["genes_completed"] == ["GAA"]
        assert partial["analysis_progress"]["pompe"]["variants_by_gene"]["GAA"] == [variant]

        assert repository.save_pathology_result(
            study_id, analyst_id, [variant], "positivo", [], None, "POMPE", True,
            "Nota de análisis",
        )

    with factory() as session:
        result = SQLAlchemyStudyRepository(session).bioinformatics_study(study_id)
        assert result["status"] == "resultado_disponible"
        assert result["results"][0]["variantes_detectadas"] == [variant]
        assert result["analysis_progress"] == {}


def test_variant_search_uses_only_genes_requested_for_assigned_study(factory):
    study_id, analyst_id = create_study(factory, status="en_analisis")
    with factory.begin() as session:
        study = session.get(StudyModel, study_id)
        study.analyst_id = analyst_id
        session.add_all(
            [
                StudyGeneModel(study_id=study_id, symbol="GAA", origin="catalogo"),
                StudyGeneModel(study_id=study_id, symbol="GBA", origin="manual"),
            ]
        )

    class CapturingApigen:
        def __init__(self):
            self.genes = []

        async def buscar_variantes(self, gen, hgvs_c, limit, offset):
            self.genes.append(gen)
            return [{"id": 1, "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}], 1

    apigen = CapturingApigen()
    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        assert repository.bioinformatics_study(study_id)["genes"] == ["GAA", "GBA"]
        use_case = BuscarVariantesApigenUseCase(repository, apigen)
        result = asyncio.run(
            use_case.execute(study_id, analyst_id, "gaa", limit=10, offset=0)
        )
        assert result["total"] == 1
        with pytest.raises(ValueError, match="genes solicitados"):
            asyncio.run(
                use_case.execute(study_id, analyst_id, "BRCA1", limit=10, offset=0)
            )
        with pytest.raises(BioinformaticsStudyConflictError):
            asyncio.run(
                use_case.execute(study_id, analyst_id + 1, "GAA", limit=10, offset=0)
            )

    assert apigen.genes == ["GAA"]


def test_variant_search_enforces_pathology_gene_association():
    from app.use_cases.bioinformatics import BuscarVariantesApigenUseCase

    repository = FakeStudyRepository()
    repository.current_status = "en_analisis"
    repository.owner = 4
    repository.study_genes = ["GAA", "GBA"]
    repository.pathologies = [
        {"code": "POMPE", "genes": ["GAA"]},
        {"code": "FABRY", "genes": ["GBA", "GAA"]},
    ]

    class CapturingApigen:
        async def buscar_variantes(self, gen, hgvs_c, limit, offset):
            del hgvs_c, limit, offset
            return [{"id": 1, "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}], 1

    use_case = BuscarVariantesApigenUseCase(repository, CapturingApigen())
    with pytest.raises(ValueError, match="genes solicitados"):
        asyncio.run(
            use_case.execute(10, 4, "GBA", codigo_patologia="POMPE")
        )
    assert asyncio.run(
        use_case.execute(10, 4, "GBA", codigo_patologia="FABRY")
    )["total"] == 1


def test_study_repository_returns_patient_data_and_completed_study_history(factory):
    from app.infrastructure.database.patient_clinical_models import (
        PatientClinicalRevision,
    )

    study_id, analyst_id = create_study(factory)
    with factory.begin() as session:
        patient = session.scalar(select(Paciente).where(Paciente.dni == "DEMO-1"))
        patient_creator = Usuario(
            username="patient-creator-history",
            role=UserRole.TREATING_PHYSICIAN,
            first_name="Doctora",
            last_name="Ficha",
            phone="000",
            email="patient-creator@example.test",
            password_hash="test-hash",
        )
        study_physician = Usuario(
            username="study-physician-history",
            role=UserRole.TREATING_PHYSICIAN,
            first_name="Medica",
            last_name="Tratante",
            phone="000",
            email="physician-history@example.test",
            password_hash="test-hash",
        )
        session.add_all([patient_creator, study_physician])
        session.flush()
        patient.created_by_physician_id = patient_creator.id
        patient.clinical_summary = "Resumen persistido en la ficha."
        session.add(
            PatientClinicalRevision(
                patient_id=patient.id,
                version=patient.version,
                changed_by_physician_id=patient_creator.id,
                changed_at=datetime.now(timezone.utc),
                snapshot={
                    "symptoms": [{"id": 1, "name": "Dato registrado"}],
                    "suspicions": [],
                },
            )
        )
        study = session.get(StudyModel, study_id)
        study.patient_snapshot = None
        study.physician_id = study_physician.id
        study.status = "resultado_disponible"
        study.analyst_id = analyst_id
        study.codigo_patologia = "CATALOG-CODE"
        study.resultado_diagnostico = "negativo"
        study.variantes_detectadas = [{"gen": "GEN-DB"}]

    with factory() as session:
        repository = SQLAlchemyStudyRepository(session)
        details = repository.bioinformatics_study(study_id)
        history = repository.list_study_history("DEMO-1")
        no_matches = repository.list_study_history("missing")

    assert details["patient"]["clinical_summary"] == "Resumen persistido en la ficha."
    assert details["patient"]["clinical_revision"]["symptoms"][0]["name"] == "Dato registrado"
    assert details["patient"]["physician"]["email"] == "physician-history@example.test"
    assert details["codigo_patologia"] == "CATALOG-CODE"
    assert [item["id"] for item in history] == [study_id]
    assert history[0]["resultado_diagnostico"] == "negativo"
    assert no_matches == []


def test_apigen_uses_expected_paths_headers_and_payload():
    seen = []

    async def responder(request):
        seen.append(request)
        return httpx.Response(
            200,
            json=[] if request.method == "GET" else {"ok": True},
        )

    async def run():
        client = ApigenClient(
            "test-key",
            base_url="https://apigen.test/rest/v1",
            transport=httpx.MockTransport(responder),
        )
        await client.buscar_variantes("BRCA1")
        await client.consultar_diagnostico("P-1", [{"id": "v1"}])
        await client.consultar_hallazgos([{"id": "v1"}], ["P-1"])

    asyncio.run(run())
    assert seen[0].url.path.endswith("/variantes")
    assert seen[0].url.params["gen"] == "eq.BRCA1"
    assert seen[0].headers["apikey"] == "test-key"
    assert seen[1].url.path.endswith("/rpc/resultado_diagnostico")
    assert seen[1].read() == b'{"p_patologia":"P-1","p_variantes":[{"id":"v1"}]}'
    assert seen[2].url.path.endswith("/rpc/hallazgos_secundarios")


def test_apigen_variant_search_sends_filters_pagination_and_count():
    seen = []

    async def responder(request):
        seen.append(request)
        return httpx.Response(
            200,
            headers={"Content-Range": "0-0/17"},
            json=[{"id": 1, "hgvs_c": "c.1A>G", "proteina": "p.1", "clasificacion": "vus"}],
        )

    async def run():
        client = ApigenClient(
            "test-key",
            base_url="https://apigen.test/rest/v1",
            transport=httpx.MockTransport(responder),
        )
        return await client.buscar_variantes("BRCA1", "c.1", 10, 5)

    items, total = asyncio.run(run())
    assert total == 17
    assert items[0]["id"] == 1
    assert seen[0].url.params["select"] == "id,hgvs_c,proteina,clasificacion"
    assert seen[0].url.params["gen"] == "eq.BRCA1"
    assert seen[0].url.params["hgvs_c"] == "ilike.*c.1*"
    assert seen[0].url.params["limit"] == "10"
    assert seen[0].url.params["offset"] == "5"
    assert seen[0].headers["Prefer"] == "count=exact"


def test_apigen_variant_lists_are_cached_by_query_and_copied():
    seen = []

    async def responder(request):
        seen.append(request)
        return httpx.Response(
            200,
            headers={"Content-Range": "0-0/1"},
            json=[
                {
                    "id": 1,
                    "hgvs_c": "c.1A>G",
                    "proteina": "p.1",
                    "clasificacion": "vus",
                }
            ],
        )

    async def run():
        client = ApigenClient(
            "test-key",
            base_url="https://apigen.test/rest/v1",
            transport=httpx.MockTransport(responder),
            list_cache=TTLListCache(ttl_seconds=600),
        )
        first = await client.buscar_variantes("BRCA1")
        first[0][0]["clasificacion"] = "modified-by-caller"
        second = await client.buscar_variantes("BRCA1")
        third = await client.buscar_variantes("BRCA2")
        return second, third

    second, third = asyncio.run(run())
    assert second[0][0]["clasificacion"] == "vus"
    assert second[1] == third[1] == 1
    assert len(seen) == 2


def test_ttl_list_cache_expires_entries(monkeypatch):
    import app.infrastructure.external_services.list_cache as cache_module

    now = [100.0]
    monkeypatch.setattr(cache_module, "monotonic", lambda: now[0])
    cache = TTLListCache(ttl_seconds=600)
    cache.set("key", [{"id": 1}])
    assert cache.get("key") == [{"id": 1}]

    now[0] = 700.0
    assert cache.get("key") is None


@pytest.mark.parametrize("status", [400, 401, 422, 500])
def test_apigen_translates_upstream_errors_with_same_status(status):
    async def responder(_request):
        return httpx.Response(status, json={"message": "invalid variant"})

    async def run():
        client = ApigenClient(
            "test-key",
            base_url="https://apigen.test/rest/v1",
            transport=httpx.MockTransport(responder),
        )
        with pytest.raises(ExternalServiceError, match="invalid variant") as error:
            await client.consultar_diagnostico("P-1", [])
        assert error.value.status_code == status

    asyncio.run(run())


def test_apigen_timeout_is_reported_as_service_unavailable():
    async def responder(_request):
        raise httpx.ReadTimeout("upstream timed out")

    async def run():
        client = ApigenClient(
            "test-key",
            base_url="https://apigen.test/rest/v1",
            transport=httpx.MockTransport(responder),
        )
        with pytest.raises(ExternalServiceError) as error:
            await client.consultar_diagnostico("P-1", [])
        assert error.value.status_code == 503

    asyncio.run(run())


def test_apigen_configuration_accepts_current_and_canonical_key_names():
    from app.config import Settings

    canonical = Settings(
        _env_file=None,
        APIGEN_API_KEY="publishable-test",
        APIGEN_BASE_URL="https://apigen.example/rest/v1",
    )
    legacy = Settings(
        _env_file=None,
        API_SECRET_KEY_API_GEN="supabase-secret-test",
        API_GEN_URL="https://apigen-legacy.example/rest/v1",
    )
    url_alias = Settings(_env_file=None, API_GEN_URL="https://apigen.example/rest/v1")
    assert canonical.apigen_api_key.get_secret_value() == "publishable-test"
    assert legacy.apigen_api_key.get_secret_value() == "supabase-secret-test"
    assert url_alias.apigen_base_url == "https://apigen.example/rest/v1"
    assert canonical.apigen_base_url == "https://apigen.example/rest/v1"


def test_apigen_configuration_requires_base_url(monkeypatch):
    import app.config as config

    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(_env_file=None))
    with pytest.raises(RuntimeError, match="API_GEN_URL"):
        config.get_apigen_base_url()


def test_notification_uses_idempotency_and_logs_accepted(caplog):
    caplog.set_level("INFO")
    seen = []

    async def responder(request):
        seen.append(request)
        return httpx.Response(
            202,
            json={
                "id": "00000000-0000-4000-8000-000000000012",
                "estado": "pendiente",
                "creado": True,
            },
        )

    async def run():
        client = NotificationClient(
            "notification-test-key", transport=httpx.MockTransport(responder)
        )
        await client.enviar_aviso_resultado(
            12,
            "Resultado",
            "Listo",
            [{"canal": "email", "destino": "patient@example.test"}],
        )

    asyncio.run(run())
    assert seen[0].url.path.endswith("/avisos")
    assert seen[0].headers["X-API-Key"] == "notification-test-key"
    assert seen[0].headers["Idempotency-Key"] == "resultado-12-aviso"
    assert b'"referencia":"12"' in seen[0].read()
    assert "Result notification accepted for study 12" in caplog.text


@pytest.mark.parametrize("status", [400, 401, 409])
def test_notification_surfaces_client_errors(status):
    async def responder(_request):
        return httpx.Response(status, json={"error": "notification rejected"})

    async def run():
        client = NotificationClient(
            "notification-test-key", transport=httpx.MockTransport(responder)
        )
        with pytest.raises(ExternalServiceError, match="notification rejected"):
            await client.enviar_aviso_resultado(
                12,
                "Asunto",
                "Mensaje",
                [{"canal": "email", "destino": "patient@example.test"}],
            )

    asyncio.run(run())


def test_notification_accepts_idempotent_duplicate():
    async def responder(_request):
        return httpx.Response(
            200,
            json={
                "id": "00000000-0000-4000-8000-000000000012",
                "estado": "pendiente",
                "creado": False,
            },
        )

    async def run():
        client = NotificationClient(
            "notification-test-key", transport=httpx.MockTransport(responder)
        )
        return await client.enviar_aviso_resultado(
            12,
            "Asunto",
            "Mensaje",
            [{"canal": "email", "destino": "patient@example.test"}],
        )

    assert asyncio.run(run()) == 200


class FakeStudyRepository:
    def __init__(self):
        self.current_status = "en_area_bioinformatica"
        self.claimed = False
        self.saved = None
        self.released = False
        self.pathologies = []
        self.include_secondary_findings = False

    def status(self, _study_id):
        return self.current_status

    def genes_for_study(self, _study_id):
        return list(getattr(self, "study_genes", []))

    def genes_for_pathology(self, study_id, code):
        pathology = next(
            (item for item in self.pathologies if item["code"].casefold() == code.casefold()),
            None,
        )
        if pathology is None or pathology.get("genes") is None:
            return self.genes_for_study(study_id)
        return list(pathology["genes"])

    def pathologies_for_study(self, _study_id):
        return list(self.pathologies)

    def notification_recipients(self, _study_id):
        return [
            {"canal": "email", "destino": "patient@example.test"},
            {"canal": "email", "destino": "physician@example.test"},
        ]

    def physician_owns_study(self, _study_id, physician_id):
        return physician_id == 7

    def claim_analysis(self, _study_id, _analyst_id):
        if self.claimed:
            return False
        self.claimed = True
        self.current_status = "en_analisis"
        return True

    def release_analysis(self, _study_id, _analyst_id):
        self.released = True
        self.current_status = "en_area_bioinformatica"
        return True

    def complete_analysis(self, _study_id, _analyst_id, result):
        self.saved = result
        self.current_status = "resultado_disponible"
        return True

    def result_for_analyst(self, _study_id, _analyst_id):
        return self.saved if self.current_status == "resultado_disponible" else None

    def list_bioinformatics_studies(self):
        return []

    def start_analysis(self, _study_id, analyst_id):
        if self.claimed:
            return False
        self.claimed = True
        self.current_status = "en_analisis"
        self.owner = analyst_id
        return True

    def claim_unassigned_analysis(self, _study_id, analyst_id):
        owner = getattr(self, "owner", None)
        if owner is None:
            self.owner = analyst_id
            return True
        return owner == analyst_id

    def analysis_owner(self, _study_id):
        return getattr(self, "owner", None)

    def bioinformatics_study(self, study_id):
        results = list(getattr(self, "results", []))
        if self.current_status == "resultado_disponible":
            result = self.saved or {}
            return {
                "id": study_id,
                "status": self.current_status,
                "results": results,
                "include_secondary_findings": self.include_secondary_findings,
                "analysis_progress": getattr(self, "analysis_progress", {}),
                **result,
            }
        return {
            "id": study_id,
            "status": self.current_status,
            "results": results,
            "include_secondary_findings": self.include_secondary_findings,
            "analysis_progress": getattr(self, "analysis_progress", {}),
        }

    def save_pathology_result(
        self, study_id, analyst_id, variantes_detectadas, resultado_diagnostico,
        hallazgos_secundarios, fecha_reevaluacion, codigo_patologia, complete,
        observaciones=None,
    ):
        entry = {
            "codigo_patologia": codigo_patologia,
            "resultado_diagnostico": resultado_diagnostico,
            "variantes_detectadas": variantes_detectadas,
            "hallazgos_secundarios": hallazgos_secundarios,
            "fecha_reevaluacion": fecha_reevaluacion.isoformat() if fecha_reevaluacion else None,
            "observaciones": observaciones,
        }
        results = [r for r in getattr(self, "results", [])
                   if r["codigo_patologia"].strip().casefold() != codigo_patologia.strip().casefold()]
        results.append(entry)
        self.results = results
        progress = getattr(self, "analysis_progress", {})
        progress.pop(codigo_patologia.strip().casefold(), None)
        self.analysis_progress = progress
        self.saved = {"id": study_id, **entry}
        self.owner = analyst_id
        self.current_status = "resultado_disponible" if complete else "en_analisis"
        return True

    def save_pathology_gene_progress(
        self, study_id, analyst_id, codigo_patologia, gen,
        variantes_detectadas, observaciones=None,
    ):
        progress = getattr(self, "analysis_progress", {})
        key = codigo_patologia.strip().casefold()
        pathology_progress = progress.setdefault(key, {
            "codigo_patologia": codigo_patologia,
            "genes_completed": [],
            "variants_by_gene": {},
            "observaciones": None,
        })
        if gen.casefold() in {item.casefold() for item in pathology_progress["genes_completed"]}:
            return False
        pathology_progress["genes_completed"].append(gen)
        pathology_progress["variants_by_gene"][gen] = variantes_detectadas
        if observaciones:
            pathology_progress["observaciones"] = observaciones
        self.analysis_progress = progress
        self.owner = analyst_id
        self.current_status = "en_analisis"
        return True

    def save_bioinformatics_result(
        self,
        study_id,
        analyst_id,
        variantes_detectadas,
        resultado_diagnostico,
        hallazgos_secundarios,
        fecha_reevaluacion,
        codigo_patologia,
        observaciones=None,
    ):
        self.current_status = "resultado_disponible"
        self.owner = analyst_id
        self.saved = {
            "id": study_id,
            "variantes_detectadas": variantes_detectadas,
            "resultado_diagnostico": resultado_diagnostico,
            "hallazgos_secundarios": hallazgos_secundarios,
            "fecha_reevaluacion": fecha_reevaluacion,
            "codigo_patologia": codigo_patologia,
            "observaciones": observaciones,
        }
        return True


class FakeApigen:
    async def consultar_diagnostico(self, _pathology, _variants):
        return {"diagnosis": "demo"}

    async def consultar_hallazgos(self, _variants, _excluded):
        return [{"finding": "demo"}]

    async def resultado_diagnostico(self, _pathology, _variants):
        return "positivo"

    async def hallazgos_secundarios(self, _variants, _excluded):
        return [{"finding": "demo"}]

    async def buscar_variantes(self, _gen, _hgvs_c, _limit, _offset):
        return [{"id": 1}], 1


class FakeNotifications:
    def __init__(self):
        self.calls = []

    async def enviar_aviso_resultado(self, **kwargs):
        self.calls.append(kwargs)
        return 202


class FakeResultNotifications:
    def __init__(self):
        self.calls = []

    async def enviar_aviso_resultado(self, **kwargs):
        self.calls.append(kwargs)
        return 202


def test_analysis_persists_result_notifies_and_retries_notification_only():
    repository = FakeStudyRepository()
    notifications = FakeNotifications()
    use_case = ProcesarAnalisisUseCase(repository, FakeApigen(), notifications)

    async def run():
        result = await use_case.execute(12, 4, "P-1", [{"id": "v1"}])
        retry = await use_case.execute(12, 4, "P-1", [{"id": "v1"}])
        return result, retry

    result, retry = asyncio.run(run())
    assert result == retry == repository.saved
    assert repository.current_status == "resultado_disponible"
    assert len(notifications.calls) == 2
    assert notifications.calls[0]["mensaje"] == (
        "Tu resultado está listo para ser consultado en la web"
    )


def test_analysis_rejects_study_already_claimed():
    repository = FakeStudyRepository()
    repository.claimed = True
    use_case = ProcesarAnalisisUseCase(repository, FakeApigen(), FakeNotifications())

    async def run():
        await use_case.execute(12, 4, "P-1", [{"id": "v1"}])

    with pytest.raises(StudyStateConflictError):
        asyncio.run(run())


def test_bioinformatics_finalizer_maps_variants_and_schedules_reassessment(monkeypatch):
    from datetime import date as real_date

    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    class FixedDate(real_date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 14)

    monkeypatch.setattr("app.use_cases.bioinformatics.date", FixedDate)
    repository = FakeStudyRepository()
    apigen = FakeApigen()
    notifications = FakeResultNotifications()
    use_case = FinalizarAnalisisBioinformaticoUseCase(
        repository, apigen, notifications
    )
    variants = [
        {
            "gen": "BRCA1",
            "hgvs_c": "c.1A>G",
            "proteina": "p.1",
            "clasificacion": "probablemente_patogenica",
        }
    ]

    result = asyncio.run(use_case.execute(10, 4, "BRCA1", variants))

    assert result["status"] == "resultado_disponible"
    assert result["resultado_diagnostico"] == "negativo"
    assert result["fecha_reevaluacion"] == FixedDate(2027, 11, 14)
    assert repository.saved["variantes_detectadas"] == variants
    assert len(notifications.calls) == 1
    assert len(notifications.calls[0]["destinatarios"]) == 2
    assert notifications.calls[0]["study_id"] == 10
    assert "variantes" not in notifications.calls[0]["mensaje"]


def test_bioinformatics_finalizer_rejects_pathology_not_requested_in_study():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    repository.pathologies = [{"code": "POMPE", "name": "Enfermedad de Pompe"}]
    use_case = FinalizarAnalisisBioinformaticoUseCase(
        repository, FakeApigen(), FakeResultNotifications()
    )
    variants = [{"gen": "GAA", "hgvs_c": "c.1A>G", "proteina": "p.1", "clasificacion": "patogenica"}]

    with pytest.raises(ValueError, match="no está entre las patologías solicitadas"):
        asyncio.run(use_case.execute(10, 4, "FABRY", variants))
    # El rechazo ocurre antes de tomar el estudio: sin efectos.
    assert repository.claimed is False
    assert repository.current_status == "en_area_bioinformatica"

    result = asyncio.run(use_case.execute(10, 4, "pompe", variants))
    assert result["codigo_patologia"] == "pompe"
    assert result["status"] == "resultado_disponible"


def test_bioinformatics_finalizer_completes_only_after_all_requested_pathologies():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    repository.pathologies = [
        {"code": "POMPE", "name": "Enfermedad de Pompe"},
        {"code": "FABRY", "name": "Enfermedad de Fabry"},
    ]
    notifications = FakeResultNotifications()
    use_case = FinalizarAnalisisBioinformaticoUseCase(repository, FakeApigen(), notifications)
    variants = [{"gen": "GAA", "hgvs_c": "c.1A>G", "proteina": "p.1", "clasificacion": "patogenica"}]

    partial = asyncio.run(use_case.execute(10, 4, "POMPE", variants))
    assert partial["status"] == "en_analisis"
    assert [r["codigo_patologia"] for r in partial["results"]] == ["POMPE"]
    assert notifications.calls == []

    complete = asyncio.run(use_case.execute(10, 4, "FABRY", variants))
    assert complete["status"] == "resultado_disponible"
    assert [r["codigo_patologia"] for r in complete["results"]] == ["POMPE", "FABRY"]
    assert len(notifications.calls) == 1


def test_bioinformatics_finalizer_restricts_genes_and_saves_optional_observations():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    repository.study_genes = ["GAA", "GBA"]
    repository.pathologies = [
        {"code": "POMPE", "name": "Enfermedad de Pompe", "genes": ["GAA"]},
        {"code": "FABRY", "name": "Enfermedad de Fabry", "genes": ["GBA", "GAA"]},
    ]
    repository.include_secondary_findings = True
    notifications = FakeResultNotifications()
    use_case = FinalizarAnalisisBioinformaticoUseCase(repository, FakeApigen(), notifications)
    wrong_gene = [{"gen": "GBA", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}]

    with pytest.raises(ValueError, match="para esta patología"):
        asyncio.run(use_case.execute(10, 4, "POMPE", wrong_gene))
    assert repository.claimed is False

    variants = [{"gen": "GAA", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}]
    result = asyncio.run(
        use_case.execute(10, 4, "POMPE", variants, observaciones="Revisar segregación.")
    )
    assert result["results"][0]["observaciones"] == "Revisar segregación."
    assert result["results"][0]["hallazgos_secundarios"] == [{"finding": "demo"}]


def test_bioinformatics_finalizer_requires_each_pathology_gene_before_publishing():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    class CapturingApigen(FakeApigen):
        def __init__(self):
            self.diagnosis_calls = []
            self.finding_calls = []

        async def resultado_diagnostico(self, pathology, variants):
            self.diagnosis_calls.append((pathology, variants))
            return "positivo"

        async def hallazgos_secundarios(self, variants, excluded):
            self.finding_calls.append((variants, excluded))
            return [{"finding": "demo"}]

    repository = FakeStudyRepository()
    repository.study_genes = ["GAA", "GBA"]
    repository.pathologies = [
        {"code": "POMPE", "name": "Enfermedad de Pompe", "genes": ["GAA", "GBA"]},
    ]
    repository.include_secondary_findings = True
    notifications = FakeResultNotifications()
    apigen = CapturingApigen()
    use_case = FinalizarAnalisisBioinformaticoUseCase(repository, apigen, notifications)
    gaa_variant = {
        "gen": "GAA",
        "hgvs_c": "c.1A>G",
        "clasificacion": "patogenica",
    }

    partial = asyncio.run(
        use_case.execute(
            10,
            4,
            "POMPE",
            [gaa_variant],
            observaciones="Revisar segregación.",
            gen="GAA",
        )
    )
    assert partial["status"] == "en_analisis"
    assert partial["results"] == []
    assert partial["analysis_progress"]["pompe"]["genes_completed"] == ["GAA"]
    assert apigen.diagnosis_calls == []
    assert notifications.calls == []

    with pytest.raises(ValueError, match="Analizá primero el gen GBA"):
        asyncio.run(use_case.execute(10, 4, "POMPE", [], gen="GAA"))

    complete = asyncio.run(use_case.execute(10, 4, "POMPE", [], gen="GBA"))
    assert complete["status"] == "resultado_disponible"
    assert complete["results"][0]["variantes_detectadas"] == [gaa_variant]
    assert complete["results"][0]["observaciones"] == "Revisar segregación."
    assert apigen.diagnosis_calls[0][1] == ["GAA:c.1A>G"]
    assert len(apigen.finding_calls) == 1
    assert notifications.calls


def test_bioinformatics_finalizer_rejects_observations_when_not_requested():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    repository.pathologies = [{"code": "POMPE", "genes": None}]
    use_case = FinalizarAnalisisBioinformaticoUseCase(
        repository, FakeApigen(), FakeResultNotifications()
    )
    variants = [{"gen": "GAA", "hgvs_c": "c.1A>G", "clasificacion": "patogenica"}]
    with pytest.raises(ValueError, match="solo se pueden registrar"):
        asyncio.run(
            use_case.execute(10, 4, "POMPE", variants, observaciones="No solicitado")
        )
    assert repository.claimed is False


def test_bioinformatics_finalizer_only_accepts_positive_with_pathogenic_variant():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    notifications = FakeResultNotifications()
    result = asyncio.run(
        FinalizarAnalisisBioinformaticoUseCase(
            repository, FakeApigen(), notifications
        ).execute(
            10,
            4,
            "BRCA1",
            [
                {
                    "gen": "BRCA1",
                    "hgvs_c": "c.1A>G",
                    "proteina": None,
                    "clasificacion": "patogenica",
                }
            ],
        )
    )
    assert result["resultado_diagnostico"] == "positivo"
    assert result["fecha_reevaluacion"] is None
    assert len(notifications.calls) == 1


def test_bioinformatics_finalizer_retries_only_notification_with_same_generic_content():
    from app.use_cases.bioinformatics import FinalizarAnalisisBioinformaticoUseCase

    repository = FakeStudyRepository()
    notifications = FakeResultNotifications()
    use_case = FinalizarAnalisisBioinformaticoUseCase(
        repository, FakeApigen(), notifications
    )
    variants = [
        {
            "gen": "BRCA1",
            "hgvs_c": "c.1A>G",
            "proteina": None,
            "clasificacion": "patogenica",
        }
    ]

    async def run():
        await use_case.execute(10, 4, "BRCA1", variants)
        return await use_case.execute(10, 4, "BRCA1", variants)

    result = asyncio.run(run())
    assert result["status"] == "resultado_disponible"
    assert len(notifications.calls) == 2
    assert notifications.calls[0] == notifications.calls[1]


def test_resend_result_notification_uses_a_new_idempotency_key_without_result_data():
    from app.use_cases.bioinformatics import ReenviarAvisoResultadoUseCase

    repository = FakeStudyRepository()
    repository.current_status = "resultado_disponible"
    notifications = FakeResultNotifications()

    asyncio.run(
        ReenviarAvisoResultadoUseCase(repository, notifications).execute(10)
    )

    assert len(notifications.calls) == 1
    assert notifications.calls[0]["idempotency_key"].startswith(
        "resultado-10-reenvio-"
    )
    assert len(notifications.calls[0]["destinatarios"]) == 2
    assert "variantes" not in notifications.calls[0]["mensaje"]


def test_resend_result_notification_requires_published_study():
    from app.use_cases.bioinformatics import (
        BioinformaticsStudyConflictError,
        ReenviarAvisoResultadoUseCase,
    )

    repository = FakeStudyRepository()
    notifications = FakeResultNotifications()

    with pytest.raises(BioinformaticsStudyConflictError):
        asyncio.run(
            ReenviarAvisoResultadoUseCase(repository, notifications).execute(10)
        )

    assert notifications.calls == []


def test_study_result_access_is_limited_to_assigned_analyst_and_attending_physician():
    from app.domain.entities.roles import UserRole
    from app.use_cases.bioinformatics import (
        BioinformaticsStudyNotFoundError,
        ObtenerResultadoEstudioUseCase,
    )

    repository = FakeStudyRepository()
    repository.current_status = "resultado_disponible"
    repository.owner = 4
    repository.saved = {"resultado_diagnostico": "negativo"}
    use_case = ObtenerResultadoEstudioUseCase(repository)

    assert (
        use_case.execute(10, 4, UserRole.BIOINFORMATICIAN)["status"]
        == "resultado_disponible"
    )
    assert (
        use_case.execute(10, 7, UserRole.TREATING_PHYSICIAN)["status"]
        == "resultado_disponible"
    )
    with pytest.raises(BioinformaticsStudyNotFoundError):
        use_case.execute(10, 8, UserRole.TREATING_PHYSICIAN)
    with pytest.raises(BioinformaticsStudyNotFoundError):
        use_case.execute(10, 9, UserRole.BIOINFORMATICIAN)
