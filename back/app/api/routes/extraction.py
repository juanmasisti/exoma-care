import hmac
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, get_enviar_notificacion_use_case, get_notification_service
from app.api.logistics_dependencies import lab_administrator, patient
from app.api.routes.extraction_centers import get_clock
from app.config import get_settings
from app.domain.entities.study import StudyStatus
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.email_resample_notifier import EmailResampleNotifier
from app.infrastructure.repositories.sqlalchemy_appointment_repository import SQLAlchemyAppointmentRepository
from app.infrastructure.repositories.sqlalchemy_sample_repository import SQLAlchemySampleRepository
from app.infrastructure.repositories.sqlalchemy_study_repository import SQLAlchemyStudyRepository
from app.use_cases.extraction import Conflict, ExtractionService, NotFound
from app.use_cases.studies import StudyService

router = APIRouter(prefix="/api", tags=["extracción"])
StudyCode = Annotated[str, Field(min_length=1, max_length=20)]
# Finito, positivo y con 2 decimales: 1.999 no se redondea a 2.00 y pasa como válida.
VolumeMl = Annotated[Decimal, Field(gt=0, max_digits=5, decimal_places=2, allow_inf_nan=False)]


def get_resample_notifier(session: Session = Depends(get_database_session)):
    # Sin Depends del caso de uso de avisos: sin NOTIFICATIONS_API_KEY tiraría al resolver dependencias
    # y daría 500 en el webhook y el seguimiento. Así el error cae en el aviso, que solo lo loguea.
    return EmailResampleNotifier(SQLAlchemyStudyRepository(session),
                                 lambda: get_enviar_notificacion_use_case(session, get_notification_service()))


def get_service(session: Session = Depends(get_database_session), notifier=Depends(get_resample_notifier)):
    # Una sola sesión: aviso, muestra, turno y estado del estudio se confirman juntos.
    return ExtractionService(SQLAlchemySampleRepository(session), SQLAlchemyAppointmentRepository(session),
                             StudyService(SQLAlchemyStudyRepository(session)), notifier)


def require_webhook_secret(x_webhook_secret: Annotated[str | None, Header()] = None) -> None:
    """El bot no es un usuario: se autentica con un secreto compartido. Sin secreto configurado, nadie entra."""
    expected = get_settings().extraction_webhook_secret
    if (expected is None or x_webhook_secret is None
            or not hmac.compare_digest(x_webhook_secret.encode(), expected.get_secret_value().encode())):
        raise HTTPException(401, detail="Aviso de extracción no autorizado.")


@contextmanager
def http_errors():
    try:
        yield
    except NotFound as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except Conflict as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


class ExtractionNoticeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_id: Annotated[str, Field(min_length=1, max_length=100)]
    study_code: StudyCode
    volume_ml: VolumeMl
    taken_at: AwareDatetime


class QualityResampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    motivo: Annotated[str, Field(min_length=1, max_length=500)]


class QualityResampleResponse(BaseModel):
    study_id: int
    study_status: str


class ExtractionNoticeResponse(BaseModel):
    sample_id: int
    sample_status: str
    study_status: str


class SampleEventResponse(BaseModel):
    from_status: str | None
    to_status: str
    reason: str | None
    at: datetime


class SampleResponse(BaseModel):
    id: int
    volume_ml: Decimal
    status: str
    is_current: bool
    events: list[SampleEventResponse]


class TrackingSummaryResponse(BaseModel):
    study_id: int
    code: str
    status: str
    stage: str
    requires_new_extraction: bool


class TrackingResponse(TrackingSummaryResponse):
    samples: list[SampleResponse]
    # Etapa → fecha en que llegó la muestra vigente. Análisis y resultado no tienen: son estados del estudio.
    stage_dates: dict[str, datetime]


@router.post("/webhooks/extraction", status_code=201, response_model=ExtractionNoticeResponse,
             dependencies=[Depends(require_webhook_secret)])
def receive_extraction_notice(body: ExtractionNoticeRequest, response: Response,
                              service: ExtractionService = Depends(get_service), now: datetime = Depends(get_clock)):
    with http_errors():
        result, created = service.registrar_aviso(body.external_id, body.study_code, body.volume_ml,
                                                  body.taken_at, now)
    if not created:
        response.status_code = 200
    return result


@router.get("/studies/tracking/mine", response_model=list[TrackingSummaryResponse])
def my_study_trackings(user: AuthenticatedUser = Depends(patient), service: ExtractionService = Depends(get_service)):
    return service.mis_seguimientos(user.id)


@router.get("/studies/{study_id}/tracking", response_model=TrackingResponse)
def study_tracking(study_id: int, user: AuthenticatedUser = Depends(patient),
                   service: ExtractionService = Depends(get_service)):
    with http_errors():
        return service.seguimiento(user.id, study_id)


@router.post("/solicitudes-estudio/{study_id}/muestras/remuestreo", response_model=QualityResampleResponse)
def request_quality_resample(study_id: PositiveInt, body: QualityResampleRequest,
                             actor: AuthenticatedUser = Depends(lab_administrator),
                             service: ExtractionService = Depends(get_service), now: datetime = Depends(get_clock)):
    """El laboratorio informa por fuera que la muestra no tiene calidad: el administrativo pide el remuestreo."""
    with http_errors():
        service.solicitar_remuestreo(study_id, body.motivo, now, actor.id)
    return {"study_id": study_id, "study_status": StudyStatus.RESAMPLE_REQUIRED.value}
