from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain.entities.indicators import Filtros, fecha_id
from app.domain.entities.study import BIOINFORMATICS_STATUSES
from app.infrastructure.warehouse.models import DimCentroModel, EtlRunModel, FactEstadoModel, FactMuestraModel, FactResultadoModel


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


class SQLAlchemyIndicatorsRepository:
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
        # Sin centro en esta tabla: el filtro de provincia no aplica (con_provincia=False).
        consulta = (
            select(FactResultadoModel.patologia_codigo.label("codigo"),
                   FactResultadoModel.patologia_nombre.label("patologia"),
                   contar_si(FactResultadoModel.con_resultado).label("con_resultado"),
                   contar_si(FactResultadoModel.positivo).label("positivos"))
            .group_by(FactResultadoModel.patologia_codigo, FactResultadoModel.patologia_nombre)
            .order_by(FactResultadoModel.patologia_nombre))
        return self._filas(filtrar(consulta, FactResultadoModel.fecha_id, filtros, con_provincia=False))

    def tiempos_bioinformaticos(self, filtros):
        # Promedio de horas por etapa bioinformática, desde fact_estado (entidad='estudio').
        # fecha_id es el día de entrada a cada estado; sin centro en estos tramos: sin provincia.
        consulta = (
            select(FactEstadoModel.estado.label("estado"),
                   func.avg(FactEstadoModel.horas).label("promedio_horas"),
                   func.sum(FactEstadoModel.horas).label("horas_total"),
                   func.count(FactEstadoModel.horas).label("tramos"))
            .where(FactEstadoModel.entidad == "estudio",
                   FactEstadoModel.estado.in_([estado.value for estado in BIOINFORMATICS_STATUSES]))
            .group_by(FactEstadoModel.estado))
        return self._filas(filtrar(consulta, FactEstadoModel.fecha_id, filtros, con_provincia=False))

    def _filas(self, consulta):
        return [dict(fila._mapping) for fila in self.session.execute(consulta)]
