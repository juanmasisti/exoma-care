"""GET /api/indicadores/... de demanda clínica (Juanma). Mismos permisos y filtros que el resto de los indicadores."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.routes.indicators import gerencia, get_filtros, get_service
from app.domain.entities.indicators import Filtros
from app.use_cases.indicators import IndicatorsService

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])


class EstudiosPorMedico(BaseModel):
    etiqueta: str  # "Médico #ID": sin datos personales en el warehouse
    especialidad: str
    estudios: int
    reanalisis: int


class PatologiaPorEdad(BaseModel):
    codigo: str
    nombre: str
    total: int
    edad_0_5: int
    edad_6_11: int
    edad_12_17: int
    edad_18_39: int
    edad_40_59: int
    edad_60_mas: int
    edad_sin_informacion: int


@router.get("/estudios-por-medico", response_model=list[EstudiosPorMedico])  # pregunta 2
def estudios_por_medico(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                        service: IndicatorsService = Depends(get_service)):
    return service.estudios_por_medico(filtros)


@router.get("/patologias-por-edad", response_model=list[PatologiaPorEdad])  # pregunta 4
def patologias_por_edad(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                        service: IndicatorsService = Depends(get_service)):
    return service.patologias_por_edad(filtros)
