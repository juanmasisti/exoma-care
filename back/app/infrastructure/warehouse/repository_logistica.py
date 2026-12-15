"""Consultas de logística: pregunta 5, tramos de pago a envío. Se mezcla en SQLAlchemyIndicatorsRepository.

Grano: una fila de fact_estado es el paso de una muestra (o un estudio) por un estado. La fecha es el día en
que entró al estado; la provincia, la del centro de la muestra (o del último turno del estudio).
"""
from sqlalchemy import and_, func, or_, select

from app.domain.entities.indicators_logistica import ETAPAS_LOGISTICAS
from app.infrastructure.warehouse.models import DimCentroModel, FactEstadoModel


class LogisticaQueries:
    session = None  # la pone SQLAlchemyIndicatorsRepository

    def tiempos_logisticos(self, filtros):
        """Horas totales y tramos terminados por entidad y estado; el servicio los agrupa en etapas."""
        from app.infrastructure.warehouse.repository import filtrar  # evita el import circular
        estados = or_(*(and_(FactEstadoModel.entidad == entidad, FactEstadoModel.estado.in_(lista))
                        for _, _, entidad, lista in ETAPAS_LOGISTICAS))
        consulta = (select(FactEstadoModel.entidad, FactEstadoModel.estado,
                           func.sum(FactEstadoModel.horas).label("horas_total"),
                           func.count(FactEstadoModel.horas).label("tramos"))  # COUNT ignora los que siguen abiertos
                    .outerjoin(DimCentroModel, DimCentroModel.id == FactEstadoModel.centro_id)
                    .where(estados)
                    .group_by(FactEstadoModel.entidad, FactEstadoModel.estado))
        return self._filas(filtrar(consulta, FactEstadoModel.fecha_id, filtros))
