from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.domain.entities.roles import UserRole
from app.infrastructure.warehouse.repository import SQLAlchemyIndicatorsRepository
from app.infrastructure.warehouse.session import get_warehouse_session
from app.use_cases.indicators import IndicatorsService

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])
gerencia = require_roles(UserRole.MEDICAL_MANAGER, UserRole.SUPER_ADMIN)


def get_service(session: Session = Depends(get_warehouse_session)):
    return IndicatorsService(SQLAlchemyIndicatorsRepository(session))


class EstadoResponse(BaseModel):
    status: str
    finished_at: datetime | None
    detail: str | None


class RemuestreoResponse(BaseModel):
    nombre: str
    provincia: str
    total: int
    descartadas: int
    porcentaje: float


@router.get("/estado", response_model=EstadoResponse | None)
def estado(_=Depends(gerencia), service: IndicatorsService = Depends(get_service)):
    return service.estado()


@router.get("/remuestreo-por-centro", response_model=list[RemuestreoResponse])
def remuestreo_por_centro(_=Depends(gerencia), service: IndicatorsService = Depends(get_service)):
    return service.remuestreo_por_centro()
