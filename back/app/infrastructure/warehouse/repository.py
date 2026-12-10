from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.infrastructure.warehouse.models import DimCentroModel, EtlRunModel, FactMuestraModel


class SQLAlchemyIndicatorsRepository:
    def __init__(self, session: Session):
        self.session = session

    def ultima_corrida(self):
        corrida = self.session.scalar(select(EtlRunModel).order_by(EtlRunModel.id.desc()).limit(1))
        if corrida is None:
            return None
        return {"status": corrida.status, "finished_at": corrida.finished_at, "detail": corrida.detail}

    def muestras_por_centro(self):
        consulta = (
            select(DimCentroModel.nombre, DimCentroModel.provincia,
                   func.count(FactMuestraModel.id).label("total"),
                   func.sum(case((FactMuestraModel.descartada, 1), else_=0)).label("descartadas"))
            .join(FactMuestraModel, FactMuestraModel.centro_id == DimCentroModel.id)
            .group_by(DimCentroModel.id))
        return [dict(fila._mapping) for fila in self.session.execute(consulta)]
