from datetime import UTC, date, datetime

from sqlalchemy import text

from app.domain.entities.indicators import fecha_id
from app.domain.entities.logistics import TIMEZONE, SampleStatus
from app.infrastructure.warehouse.models import FactMuestraModel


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
