"""GET /api/indicadores/... de estudios y pagos (Tomás). Mismos permisos y filtros que el resto de los indicadores."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.routes.indicators import gerencia, get_filtros, get_service
from app.domain.entities.indicators import Filtros
from app.use_cases.indicators import IndicatorsService

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])


class EstudiosPorMes(BaseModel):
    mes: str
    etiqueta: str
    estudios: int


class EstudiosPorPatologia(BaseModel):
    codigo: str
    nombre: str
    estudios: int


class EtapaEmbudo(BaseModel):
    etapa: int
    nombre: str
    estudios: int
    porcentaje: float


class DuracionPorMes(BaseModel):
    mes: str
    etiqueta: str
    dias_promedio: float
    estudios: int


class IngresosPorMes(BaseModel):
    mes: str
    etiqueta: str
    pagos: int
    paciente_usd_cents: int
    obra_social_usd_cents: int
    usd_cents: int
    ars_cents: int


class ObraSocial(BaseModel):
    nombre: str
    pagos: int
    usd_cents: int
    porcentaje: float


class CoberturaPromedio(BaseModel):
    nombre: str
    pagos: int
    cobertura_promedio: float
    paciente_promedio_usd_cents: int
    obra_social_promedio_usd_cents: int


class Coberturas(BaseModel):
    nombre: str
    solicitadas: int
    autorizadas: int
    rechazadas: int
    pendientes: int
    porcentaje_rechazo: float
    horas_promedio: float | None


class MedioDePago(BaseModel):
    codigo: str
    nombre: str
    pagos: int
    usd_cents: int
    porcentaje: float


class Cuotas(BaseModel):
    cuotas: int
    etiqueta: str
    pagos: int
    porcentaje: float


class CuponesPorMedico(BaseModel):
    etiqueta: str
    especialidad: str
    cupones: int
    descuento_usd_cents: int


class IngresosPorPatologia(BaseModel):
    codigo: str
    nombre: str
    pagos: int
    usd_cents: int
    ticket_promedio_usd_cents: int


class ReanalisisPorPatologia(BaseModel):
    codigo: str
    nombre: str
    reanalisis: int
    porcentaje: float


# ruta -> (método del servicio, modelo de cada fila). Una por pregunta; los paneles las piden por nombre.
INDICADORES = {
    "estudios-por-mes": ("estudios_por_mes", EstudiosPorMes),  # 1
    "estudios-por-patologia": ("estudios_por_patologia", EstudiosPorPatologia),  # 1
    "embudo-estudios": ("embudo_estudios", EtapaEmbudo),  # 3
    "duracion-por-mes": ("duracion_por_mes", DuracionPorMes),  # 6
    "ingresos-por-mes": ("ingresos_por_mes", IngresosPorMes),  # 12
    "obras-sociales": ("obras_sociales", ObraSocial),  # 13
    "cobertura-por-obra-social": ("cobertura_por_obra_social", CoberturaPromedio),  # 14
    "coberturas": ("coberturas", Coberturas),  # 15
    "medios-de-pago": ("medios_de_pago", MedioDePago),  # 16
    "cuotas": ("cuotas", Cuotas),  # 16
    "cupones-por-medico": ("cupones_por_medico", CuponesPorMedico),  # 17
    "ingresos-por-patologia": ("ingresos_por_patologia", IngresosPorPatologia),  # 18
    "reanalisis-por-patologia": ("reanalisis_por_patologia", ReanalisisPorPatologia),  # 21
}


def _registrar(ruta: str, metodo: str, modelo: type[BaseModel]):
    def indicador(_=Depends(gerencia), filtros: Filtros = Depends(get_filtros),
                  service: IndicatorsService = Depends(get_service)):
        return getattr(service, metodo)(filtros)
    indicador.__name__ = metodo
    router.add_api_route(f"/{ruta}", indicador, methods=["GET"], response_model=list[modelo])


for _ruta, (_metodo, _modelo) in INDICADORES.items():
    _registrar(_ruta, _metodo, _modelo)
