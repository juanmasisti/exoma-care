from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain.entities.indicators import Filtros, fecha_id
from app.domain.entities.study import BIOINFORMATICS_STATUSES
from app.infrastructure.warehouse.models import DimCentroModel, EtlRunModel, FactEstadoModel, FactMuestraModel, FactResultadoModel
from app.infrastructure.warehouse.repository_clinica import DemandaClinicaQueries
from app.infrastructure.warehouse.repository_estudios import EstudiosPagosQueries
from app.infrastructure.warehouse.repository_logistica import LogisticaQueries


def contar_si(condicion):
    """COUNT de las filas que cumplen la condición."""
    return func.sum(case((condicion, 1), else_=0))


def filtrar(consulta, columna_fecha, filtros: Filtros, con_provincia=True):
    # fecha_id es AAAAMMDD: comparar números es comparar fechas, sin join a dim_fecha.
    if filtros.desde:
        consulta = consulta.where(columna_fecha >= fecha_id(filtros.desde))
    if filtros.hasta:
        consulta = consulta.where(columna_fecha <= fecha_id(filtros.hasta))
    if filtros.provincia and con_provincia:
        consulta = consulta.where(DimCentroModel.provincia == filtros.provincia)
    return consulta


class SQLAlchemyIndicatorsRepository(EstudiosPagosQueries, DemandaClinicaQueries, LogisticaQueries):  # cada área suma su mezcla
    def __init__(self, session: Session):
        self.session = session

    def ultima_corrida(self):
        corrida = self.session.scalar(select(EtlRunModel).order_by(EtlRunModel.id.desc()).limit(1))
        if corrida is None:
            return None
        return {"status": corrida.status, "finished_at": corrida.finished_at, "detail": corrida.detail}

    def provincias(self):
        return list(self.session.scalars(select(DimCentroModel.provincia).distinct().order_by(DimCentroModel.provincia)))

    def muestras_por_centro(self, filtros):
        consulta = (
            select(DimCentroModel.nombre, DimCentroModel.provincia,
                   func.count(FactMuestraModel.id).label("total"),
                   contar_si(FactMuestraModel.descartada).label("descartadas"))
            .join(FactMuestraModel, FactMuestraModel.centro_id == DimCentroModel.id)
            .group_by(DimCentroModel.id))
        return self._filas(filtrar(consulta, FactMuestraModel.fecha_id, filtros))

    def resultados_por_patologia(self, filtros):
                # Los códigos de Apigen no distinguen mayúsculas (el catálogo DEMO usa "fabry"): se agrupan juntos.
        codigo = func.upper(FactResultadoModel.patologia_codigo)
        consulta = (
            select(codigo.label("codigo"),
                   func.max(FactResultadoModel.patologia_nombre).label("patologia"),
                   contar_si(FactResultadoModel.con_resultado).label("con_resultado"),
                   contar_si(FactResultadoModel.positivo).label("positivos"))
            .outerjoin(DimCentroModel, DimCentroModel.id == FactResultadoModel.centro_id)
            .group_by(codigo)
            .order_by(func.max(FactResultadoModel.patologia_nombre)))
        return self._filas(filtrar(consulta, FactResultadoModel.fecha_id, filtros))

    def tiempos_hasta_resultado(self, filtros):
        """Pregunta 7: un estudio por fila (fact_resultado tiene una por patología), con resultado y sus días."""
        por_estudio = (
            select(FactResultadoModel.estudio_origen_id,
                   func.max(FactResultadoModel.es_pompe_urgente).label("urgente"),
                   func.max(FactResultadoModel.dias_hasta_resultado).label("dias"))
            .outerjoin(DimCentroModel, DimCentroModel.id == FactResultadoModel.centro_id)
            .where(FactResultadoModel.dias_hasta_resultado.is_not(None))
            .group_by(FactResultadoModel.estudio_origen_id))
        return self._filas(filtrar(por_estudio, FactResultadoModel.fecha_id, filtros))

    def tiempos_bioinformaticos(self, filtros):
        # Promedio de horas por etapa bioinformática, desde fact_estado (entidad='estudio').
        # fecha_id es el día de entrada a cada estado; la provincia, la del centro del último turno del estudio.
        consulta = (
            select(FactEstadoModel.estado.label("estado"),
                   func.avg(FactEstadoModel.horas).label("promedio_horas"),
                   func.sum(FactEstadoModel.horas).label("horas_total"),
                   func.count(FactEstadoModel.horas).label("tramos"))
            .outerjoin(DimCentroModel, DimCentroModel.id == FactEstadoModel.centro_id)
            .where(FactEstadoModel.entidad == "estudio",
                   FactEstadoModel.estado.in_([estado.value for estado in BIOINFORMATICS_STATUSES]))
            .group_by(FactEstadoModel.estado))
        return self._filas(filtrar(consulta, FactEstadoModel.fecha_id, filtros))

    def _filas(self, consulta):
        return [dict(fila._mapping) for fila in self.session.execute(consulta)]
