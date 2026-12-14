"""Corre el ETL completo: python -m etl (desde back)."""
import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from app.infrastructure.warehouse.models import EtlRunModel
from app.infrastructure.warehouse.session import WarehouseBase, warehouse_engine
from etl.dimensions import cargar_dim_centro, cargar_dim_fecha
from etl.dimensions_clinica import (
    cargar_dimensiones_clinicas, contar_dimensiones_clinicas, leer_estudios_clinicos,
)
from etl.extract import origen_solo_lectura
from etl.facts_logistica import cargar_fact_muestra, dia_argentina, leer_muestras
from etl.staging import copiar_a_staging

# Desde antes del primer dato hasta un año adelante (los turnos futuros también tienen fecha).
PRIMER_DIA = date(2025, 1, 1)


def correr_etl(origen, destino) -> dict:
    WarehouseBase.metadata.create_all(destino)
    with Session(destino) as session:
        corrida = EtlRunModel(started_at=datetime.now(UTC), status="running")
        session.add(corrida)
        session.commit()
        try:
            copiar_a_staging(origen, destino)
            # Recarga completa: se tiran y se recrean todas menos el historial de corridas.
            # Recrearlas (y no solo vaciarlas) hace que una columna nueva en models.py aparezca sola.
            tablas = [t for t in WarehouseBase.metadata.sorted_tables if t.name != "etl_runs"]
            WarehouseBase.metadata.drop_all(destino, tables=tablas)
            WarehouseBase.metadata.create_all(destino, tables=tablas)
            estudios = leer_estudios_clinicos(session)
            dias = [dia_argentina(e.created_at) for e in estudios]
            cargar_dim_fecha(session, min([PRIMER_DIA, *dias]),
                             max([date.today() + timedelta(days=365), *dias]))
            centros = cargar_dim_centro(session)
            # Este contexto se pasará a fact_estudio al integrar su cargador.
            cargar_dimensiones_clinicas(session, estudios)
            session.flush()
            muestras = leer_muestras(session)
            filas = {"fact_muestra": cargar_fact_muestra(session, muestras, centros),
                     **contar_dimensiones_clinicas(session)}
            corrida.status, corrida.detail = "ok", json.dumps(filas)
        except Exception as error:
            session.rollback()
            corrida.status, corrida.detail = "error", str(error)
            raise
        finally:
            corrida.finished_at = datetime.now(UTC)
            session.merge(corrida)
            session.commit()
    return filas


if __name__ == "__main__":
    print(correr_etl(origen_solo_lectura(), warehouse_engine))
