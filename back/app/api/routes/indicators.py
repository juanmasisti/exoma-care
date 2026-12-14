from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.domain.entities.indicators import Filtros
from app.domain.entities.roles import UserRole
from app.infrastructure.warehouse.repository import SQLAlchemyIndicatorsRepository
from app.infrastructure.warehouse.session import get_warehouse_session
from app.use_cases.indicators import IndicatorsService

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])
gerencia = require_roles(UserRole.MEDICAL_MANAGER, UserRole.SUPER_ADMIN)


def get_service(session: Session = Depends(get_warehouse_session)):
    return IndicatorsService(SQLAlchemyIndicatorsRepository(session))


def get_filtros(desde: date | None = None, hasta: date | None = None,
                provincia: str | None = Query(default=None, max_length=60)) -> Filtros:
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=422, detail="La fecha desde no puede ser posterior a la fecha hasta.")
    return Filtros(desde, hasta, provincia or None)


class EstadoResponse(BaseModel):
    status: str
    finished_at: datetime | None
    detail: str | None


class ResumenResponse(BaseModel):
    muestras: int
    tasa_remuestreo: float
    # Estudios y pagos (Tomás).
    estudios: int = 0
    dias_punta_a_punta: float | None = None
    ingresos_usd_cents: int = 0
    ingresos_ars_cents: int = 0


class RemuestreoResponse(BaseModel):
    nombre: str
    provincia: str
    total: int
    descartadas: int
    porcentaje: float


@router.get("/estado", response_model=EstadoResponse | None)
def estado(_=Depends(gerencia), service: IndicatorsService = Depends(get_service)):
    return service.estado()


@router.get("/provincias", response_model=list[str])
def provincias(_=Depends(gerencia), service: IndicatorsService = Depends(get_service)):
    return service.provincias()


@router.get("/resumen", response_model=ResumenResponse)
def resumen(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
            service: IndicatorsService = Depends(get_service)):
    return service.resumen(filtros)


@router.get("/remuestreo-por-centro", response_model=list[RemuestreoResponse])
def remuestreo_por_centro(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                          service: IndicatorsService = Depends(get_service)):
    return service.remuestreo_por_centro(filtros)


class ResultadosPorPatologiaResponse(BaseModel):
    codigo: str
    patologia: str
    con_resultado: int
    positivos: int
    porcentaje: float


@router.get("/resultados-por-patologia", response_model=list[ResultadosPorPatologiaResponse])
def resultados_por_patologia(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                             service: IndicatorsService = Depends(get_service)):
    return service.resultados_por_patologia(filtros)


class TiemposBioinformaticosResponse(BaseModel):
    estado: str
    promedio_horas: float
    horas_total: float
    tramos: int


@router.get("/tiempos-bioinformaticos", response_model=list[TiemposBioinformaticosResponse])
def tiempos_bioinformaticos(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                             service: IndicatorsService = Depends(get_service)):
    return service.tiempos_bioinformaticos(filtros)


class PompeUrgenteResponse(BaseModel):
    grupo: str
    estudios: int
    dias_promedio: float


@router.get("/pompe-urgente", response_model=list[PompeUrgenteResponse])
def pompe_urgente(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                  service: IndicatorsService = Depends(get_service)):
    return service.pompe_urgente(filtros)
