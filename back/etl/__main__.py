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
from etl.dimensions_pagos import cargar_dim_medio_pago, cargar_dim_obra_social, claves_medicos
from etl.extract import origen_solo_lectura
from etl.facts_estudios import (
    cargar_fact_estado_estudios, cargar_fact_estudio, eventos_de_estado, leer_estudios, pagos_por_estudio,
)
from etl.facts_pagos import cargar_fact_pago, medicos_de_cupones
from etl.facts_bioinformatica import cargar_fact_estado_bio, cargar_fact_resultado
from etl.facts_bioinformatica import leer_estudios as leer_estudios_bio
from etl.facts_logistica import cargar_fact_estado_logistica, cargar_fact_muestra, dia_argentina, leer_muestras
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
            contextos = cargar_dimensiones_clinicas(session, estudios)
            session.flush()
            muestras = leer_muestras(session)
            filas = {"fact_muestra": cargar_fact_muestra(session, muestras, centros),
                     **contar_dimensiones_clinicas(session),
                     **cargar_estudios_y_pagos(session, contextos, centros),
                     **cargar_bioinformatica(session, centros)}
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


def cargar_estudios_y_pagos(session, contextos, centros) -> dict[str, int]:
    """Hechos de estudios y pagos (Tomás), sobre las dimensiones clínicas de Juanma.

    También los tramos logísticos de fact_estado: usan el mismo historial de estudios y el centro de cada uno.
    """
    obras_sociales = cargar_dim_obra_social(session)
    medios = cargar_dim_medio_pago(session)
    medicos = claves_medicos(session, medicos_de_cupones(session).values())
    estudios = leer_estudios(session)
    eventos = eventos_de_estado(session)
    pagos = pagos_por_estudio(session)
    claves = cargar_fact_estudio(session, estudios, contextos, centros, obras_sociales, pagos, eventos)
    centros_por_estudio = {e.id: centros.get(e.centro_origen_id) for e in estudios}
    return {**cargar_fact_estado_logistica(session, centros, eventos, centros_por_estudio),
            "fact_estudio": len(claves),
            "fact_estado_estudios": cargar_fact_estado_estudios(session, eventos, centros_por_estudio),
            "fact_pago": cargar_fact_pago(session, pagos, claves,
                                          {e: c.medico_id for e, c in contextos.items()}, medicos,
                                          obras_sociales, medios)}


def cargar_bioinformatica(session, centros) -> dict[str, int]:
    """Hechos de bioinformática (Camila). La provincia de cada estudio sale del centro de su último turno."""
    estudios = leer_estudios_bio(session)
    centros_por_estudio = {e.id: centros.get(e.centro_origen_id) for e in estudios}
    return {"fact_resultado": cargar_fact_resultado(session, estudios, centros),
            "fact_estado_bio": cargar_fact_estado_bio(session, centros_por_estudio)}


if __name__ == "__main__":
    print(correr_etl(origen_solo_lectura(), warehouse_engine))
