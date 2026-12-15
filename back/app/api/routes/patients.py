import secrets
from collections.abc import Callable
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.api.dependencies import get_database_session, get_enviar_notificacion_use_case
from app.api.study_dependencies import get_study_request_service_factory
from app.api.study_http import HANDLED_ERRORS, to_http_error
from app.domain.dtos.notification_dto import NotificacionInput
from app.domain.entities.clinical_patient import PatientData
from app.domain.entities.roles import UserRole
from app.domain.entities.user import AuthenticatedUser
from app.domain.interfaces.patient_repository import PatientConflict
from app.infrastructure.repositories.sqlalchemy_patient_repository import SQLAlchemyPatientRepository
from app.infrastructure.repositories.sqlalchemy_pathology_repository import SQLAlchemyPathologyRepository
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.patients import ClinicalValidationError, PatientClinicalService
from app.use_cases.notifications import EnviarNotificacionUseCase
from app.use_cases.study_requests import StudyRequestService

router = APIRouter(prefix="/api/patients", tags=["pacientes e información clínica"])
physician = require_roles(UserRole.TREATING_PHYSICIAN)


def get_service(session: Session = Depends(get_database_session)):
    return PatientClinicalService(SQLAlchemyPatientRepository(session), SQLAlchemyPathologyRepository(session))


class PatientRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    dni: str = Field(min_length=1, max_length=30)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    birth_date: date
    phone: str = Field(min_length=1, max_length=30)
    email: str = Field(min_length=1, max_length=255)
    clinical_summary: str = Field(min_length=1, max_length=20000)
    suspicion_type: Literal["clinical", "family"]
    family_history: str = Field(default="", max_length=10000)
    pathology_ids: list[PositiveInt] = Field(min_length=1, max_length=100)
    symptom_ids: list[PositiveInt] = Field(default_factory=list, max_length=100)

    def to_domain(self):
        data = self.model_dump(exclude={"version", "initial_study"})
        data["pathology_ids"] = tuple(data["pathology_ids"])
        data["symptom_ids"] = tuple(data["symptom_ids"])
        return PatientData(**data)


class PatientUpdateRequest(PatientRequest):
    version: PositiveInt


class InitialStudyRequest(BaseModel):
    """Solicitud de estudio que la médica carga junto con el alta del paciente (primera consulta)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pathology_codes: list[str] = Field(min_length=1, max_length=20)
    additional_genes: list[str] = Field(default_factory=list, max_length=200)
    include_secondary_findings: bool = False


class PatientCreateRequest(PatientRequest):
    initial_study: InitialStudyRequest | None = None


class PatientSummary(BaseModel):
    id: int
    dni: str
    first_name: str
    last_name: str
    birth_date: date | None
    suspicion_type: str | None
    pathology_names: list[str]
    version: int
    access_status: Literal["pending", "linked"]
    updated_at: datetime | None
    clinical_record_complete: bool


class PatientListResponse(BaseModel):
    items: list[PatientSummary]
    total: int
    limit: int
    offset: int


class PatientResponse(BaseModel):
    id: int
    dni: str
    first_name: str
    last_name: str
    birth_date: date | None
    phone: str
    email: str
    clinical_summary: str
    suspicion_type: str | None
    family_history: str
    pathology_ids: list[int]
    symptom_ids: list[int]
    suspicions: list[dict]
    symptoms: list[dict]
    version: int
    created_by_physician_id: int | None
    access_status: Literal["pending", "linked"]
    created_at: datetime | None
    updated_at: datetime | None
    clinical_record_complete: bool
    initial_study_id: int | None = None


class EvaluationResponse(BaseModel):
    valid: bool
    results: list[dict]


def clinical_error(exc):
    if isinstance(exc, ClinicalValidationError):
        raise HTTPException(422, detail={"message": str(exc), "results": exc.results}) from exc
    code = 404 if isinstance(exc, LookupError) else 409 if isinstance(exc, PatientConflict) else 422
    raise HTTPException(code, detail=str(exc)) from exc


@router.get("", response_model=PatientListResponse)
def list_patients(q: str = Query(default="", max_length=100), limit: int = Query(default=20, ge=1, le=100),
                  offset: int = Query(default=0, ge=0), actor: AuthenticatedUser = Depends(physician),
                  service: PatientClinicalService = Depends(get_service)):
    # Cada médico ve las fichas que creó, las que el paciente le compartió y las sin creador registrado.
    return service.patients.list(actor.id, q, limit, offset)


@router.post("/validate", response_model=EvaluationResponse)
def evaluate_patient(body: PatientRequest, _actor: AuthenticatedUser = Depends(physician),
                     service: PatientClinicalService = Depends(get_service)):
    try:
        _, evaluation = service.evaluate(body.to_domain())
        return evaluation
    except ValueError as exc:
        clinical_error(exc)


@router.post("", response_model=PatientResponse, status_code=201)
async def create_patient(body: PatientCreateRequest, actor: AuthenticatedUser = Depends(physician),
                         service: PatientClinicalService = Depends(get_service),
                         study_service: Callable[[], StudyRequestService] = Depends(get_study_request_service_factory),
                         session: Session = Depends(get_database_session),
                         notifications: EnviarNotificacionUseCase = Depends(get_enviar_notificacion_use_case)):
    temporary_password = secrets.token_urlsafe(18)
    initial = body.initial_study
    prepared = None
    studies = study_service() if initial is not None else None
    if initial is not None:
        # Se valida la ficha y se consulta Apigen antes de escribir: si algo falla, no queda nada guardado.
        try:
            _, evaluation = service.evaluate(body.to_domain())
            if not evaluation["valid"]:
                raise ClinicalValidationError(evaluation["results"])
        except (ValueError, LookupError) as exc:
            clinical_error(exc)
        try:
            prepared = await studies.preparar_estudio(initial.pathology_codes, initial.additional_genes)
        except HANDLED_ERRORS as exc:
            raise to_http_error(exc) from exc
    # Paciente, cuenta, estudio inicial y correo de credenciales van juntos: todo se guarda sin confirmar,
    # se envía el correo y recién entonces se hace el commit. Si el correo falla no queda nada guardado y
    # la médica puede reintentar el alta con el mismo DNI y email.
    try:
        patient = service.save(body.to_domain(), actor.id, None, account_password=temporary_password, commit=False)
    except (ValueError, LookupError) as exc:
        session.rollback()
        clinical_error(exc)
    try:
        patient["initial_study_id"] = None
        if prepared is not None:
            pathologies, genes, pathology_genes = prepared
            study = studies.crear_preparado(
                physician_id=actor.id,
                patient_id=patient["id"],
                pathologies=pathologies,
                genes=genes,
                pathology_genes=pathology_genes,
                include_secondary_findings=initial.include_secondary_findings,
                commit=False,
            )
            patient["initial_study_id"] = study["id"]
        message = (
            f"Hola {patient['first_name']},\n\n"
            "Se creó tu cuenta de acceso al portal de Exoma Care.\n"
            f"Usuario: {patient['email']}\n"
            f"Contraseña temporal: {temporary_password}\n\n"
            "Iniciá sesión con estas credenciales. En el primer ingreso vas a tener "
            "que elegir una contraseña nueva."
        )
        try:
            await notifications.execute(
                NotificacionInput(
                    asunto="Tus credenciales de acceso a Exoma Care",
                    mensaje=message,
                    destinatarios=[patient["email"]],
                    # Única por alta: el id de un paciente borrado se reutiliza y el servicio de avisos
                    # rechaza (409) una clave repetida con otro contenido.
                    idempotency_key=f"patient-{patient['id']}-initial-credentials-{secrets.token_hex(8)}",
                    referencia=str(patient["id"]),
                )
            )
        except ExternalServiceError as exc:
            session.rollback()
            raise HTTPException(
                status_code=503,
                detail="No se pudo enviar el correo de acceso. No se guardó el paciente; probá de nuevo.",
            ) from exc
        session.commit()
    except HTTPException:
        raise
    except Exception:
        session.rollback()
        raise
    return patient


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: PositiveInt, actor: AuthenticatedUser = Depends(physician),
                service: PatientClinicalService = Depends(get_service)):
    try:
        return service.get(patient_id, actor.id)
    except LookupError as exc:
        clinical_error(exc)


@router.put("/{patient_id}", response_model=PatientResponse)
def update_patient(patient_id: PositiveInt, body: PatientUpdateRequest, actor: AuthenticatedUser = Depends(physician),
                   service: PatientClinicalService = Depends(get_service)):
    try:
        return service.save(body.to_domain(), actor.id, actor.id, patient_id, body.version)
    except (ValueError, LookupError) as exc:
        clinical_error(exc)


@router.get("/{patient_id}/history")
def patient_history(patient_id: PositiveInt, actor: AuthenticatedUser = Depends(physician),
                    service: PatientClinicalService = Depends(get_service)):
    try:
        service.get(patient_id, actor.id)
        return service.patients.history(patient_id)
    except LookupError as exc:
        clinical_error(exc)
