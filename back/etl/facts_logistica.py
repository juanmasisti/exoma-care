from datetime import UTC, date, datetime

from sqlalchemy import text

from app.domain.entities.indicators import fecha_id
from app.domain.entities.logistics import TIMEZONE, SampleStatus
from app.domain.entities.indicators_logistica import ESTADOS_ESTUDIO_LOGISTICA, ESTADOS_MUESTRA
from app.infrastructure.warehouse.models import FactEstadoModel, FactMuestraModel
from etl.facts_estudios import dia, horas, momento


def dia_argentina(valor) -> date:
    # En la operativa se guarda en UTC; los reportes se leen en hora argentina.
    momento = datetime.fromisoformat(str(valor))
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=UTC)
    return momento.astimezone(TIMEZONE).date()


def leer_muestras(session):
    return session.execute(text(
        "SELECT s.id, s.status, s.volume_ml, a.center_id, n.received_at "
        "FROM stg_samples s "
        "JOIN stg_appointments a ON a.id = s.appointment_id "
        "JOIN stg_extraction_notices n ON n.id = s.extraction_notice_id")).all()


def cargar_fact_muestra(session, muestras, centros: dict[int, int]) -> int:
    for m in muestras:
        session.add(FactMuestraModel(
            muestra_origen_id=m.id, fecha_id=fecha_id(dia_argentina(m.received_at)), centro_id=centros[m.center_id],
            estado=m.status, descartada=m.status == SampleStatus.DISCARDED.value, volumen_ml=m.volume_ml))
    return len(muestras)


# --- Pregunta 5, tramos logísticos: cuánto pasa cada muestra (o estudio) en cada estado ---

def eventos_de_muestras(session) -> dict[int, list[tuple]]:
    """Cambios de estado de cada muestra según sample_events, en orden: [(cuándo, estado nuevo)]."""
    por_muestra: dict[int, list[tuple]] = {}
    for fila in session.execute(text(
            "SELECT sample_id, at, to_status FROM stg_sample_events ORDER BY sample_id, at, id")):
        por_muestra.setdefault(fila.sample_id, []).append((momento(fila.at), fila.to_status))
    return por_muestra


def centros_de_muestras(session, centros: dict[int, int]) -> dict[int, int | None]:
    filas = session.execute(text(
        "SELECT s.id, a.center_id FROM stg_samples s LEFT JOIN stg_appointments a ON a.id = s.appointment_id"))
    return {fila.id: centros.get(fila.center_id) for fila in filas}


def cargar_tramos(session, entidad: str, eventos: dict[int, list[tuple]], estados, centros) -> int:
    """Una fila de fact_estado por cada paso por uno de `estados`: entra con el cambio y sale con el siguiente.

    Si todavía no salió, `salida` y `horas` quedan vacías: no cuenta en los promedios.
    """
    cargadas = 0
    for origen_id, cambios in eventos.items():
        for indice, (entrada, estado) in enumerate(cambios):
            if estado not in estados:
                continue
            salida = cambios[indice + 1][0] if indice + 1 < len(cambios) else None
            session.add(FactEstadoModel(
                entidad=entidad, entidad_origen_id=origen_id, estado=estado, fecha_id=dia(entrada),
                centro_id=centros.get(origen_id), entrada=entrada.replace(tzinfo=None),
                salida=salida.replace(tzinfo=None) if salida else None, horas=horas(entrada, salida)))
            cargadas += 1
    return cargadas


def cargar_fact_estado_logistica(session, centros: dict[int, int], eventos_estudios,
                                 centros_por_estudio: dict[int, int | None]) -> dict[str, int]:
    """Tramos de muestras (retiro, viaje, lote, envío) y el de turno a extracción de cada estudio."""
    return {
        "fact_estado_muestras": cargar_tramos(session, "muestra", eventos_de_muestras(session), ESTADOS_MUESTRA,
                                              centros_de_muestras(session, centros)),
        "fact_estado_turnos": cargar_tramos(session, "estudio", eventos_estudios, ESTADOS_ESTUDIO_LOGISTICA,
                                            centros_por_estudio),
    }
