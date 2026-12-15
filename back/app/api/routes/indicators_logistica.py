"""GET /api/indicadores/... de logística. Mismos permisos y filtros que el resto de los indicadores."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.routes.indicators import gerencia, get_filtros, get_service
from app.domain.entities.indicators import Filtros
from app.use_cases.indicators import IndicatorsService

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])


class TiempoLogistico(BaseModel):
    etapa: int
    nombre: str
    promedio_horas: float
    tramos: int
    cuello_de_botella: bool


@router.get("/tiempos-logisticos", response_model=list[TiempoLogistico])  # pregunta 5 (logística)
def tiempos_logisticos(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                       service: IndicatorsService = Depends(get_service)):
    return service.tiempos_logisticos(filtros)
