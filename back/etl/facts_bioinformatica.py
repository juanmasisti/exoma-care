"""Hechos de bioinformática (Camila): resultado por patología y tiempos en área / en análisis.

No depende de fact_estudio (Tomás) ni de dim_patologia (Juanma): lee el staging y escribe
su propia tabla (`fact_resultado`) más las filas bio de `fact_estado` (modelo de Ivo).
Las etapas salen de `audit_log` (entity='studies'); si studies todavía no se audita,
devuelve 0 filas y se activa solo cuando empiece a auditarse.
"""
import json
from datetime import UTC, datetime

from sqlalchemy import text

from app.domain.entities.indicators import fecha_id
from app.domain.entities.logistics import is_urgent_pompe
from app.domain.entities.study import BIOINFORMATICS_STATUSES, StudyStatus
from app.use_cases.sample_sets import pompe_reference_date
from app.infrastructure.warehouse.models import FactEstadoModel, FactResultadoModel
from etl.facts_logistica import dia_argentina

ESTADOS_BIO = {estado.value for estado in BIOINFORMATICS_STATUSES}


def _momento(valor) -> datetime:
    momento = valor if isinstance(valor, datetime) else datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    return momento.astimezone(UTC) if momento.tzinfo else momento.replace(tzinfo=UTC)


def leer_estudios(session):
    return session.execute(text(
        "SELECT s.id, s.status, s.original_study_id, s.resultado_diagnostico, s.created_at, "
        "p.code, p.name, pa.fecha_nacimiento, "
        "(SELECT a.center_id FROM stg_appointments a WHERE a.study_id = s.id "
        " ORDER BY a.created_at DESC, a.id DESC LIMIT 1) AS centro_origen_id FROM stg_studies s "
        "JOIN stg_study_pathologies p ON p.study_id = s.id "
        "LEFT JOIN stg_patients pa ON pa.id = s.patient_id ORDER BY s.id, p.code")).all()


def _es_urgente(codigos, nacimiento, creado) -> bool:
    """Misma regla que el armado de lotes: Pompe en menor de 4 meses al dar de alta el estudio."""
    if nacimiento is None:
        return False
    nacido = nacimiento if not isinstance(nacimiento, str) else datetime.fromisoformat(nacimiento).date()
    return is_urgent_pompe(codigos, nacido, pompe_reference_date(_momento(creado)))


def cargar_fact_resultado(session, estudios, centros: dict[int, int]) -> int:
    codigos: dict[int, list[str]] = {}
    for estudio in estudios:
        codigos.setdefault(estudio.id, []).append(estudio.code)
    eventos = _eventos_por_estudio(session)
    for estudio in estudios:
        con_resultado = bool(estudio.resultado_diagnostico)
        resultado = next((at for at, estado in eventos.get(estudio.id, ())
                          if estado == StudyStatus.RESULT_AVAILABLE.value), None)
        session.add(FactResultadoModel(
            estudio_origen_id=estudio.id,
            fecha_id=fecha_id(dia_argentina(estudio.created_at)),
            patologia_codigo=estudio.code, patologia_nombre=estudio.name,
            estado_actual=str(estudio.status),
            con_resultado=con_resultado,
            positivo=estudio.resultado_diagnostico == "positivo",
            es_reanalisis=estudio.original_study_id is not None,
            es_pompe_urgente=_es_urgente(codigos[estudio.id], estudio.fecha_nacimiento, estudio.created_at),
            dias_hasta_resultado=round((resultado - _momento(estudio.created_at)).total_seconds() / 86400, 2)
            if resultado else None,
            centro_id=centros.get(estudio.centro_origen_id)))
    return len(estudios)


def _eventos_por_estudio(session):
    filas = session.execute(text(
        "SELECT entity_id, at, changes FROM stg_audit_log "
        "WHERE entity = 'studies' ORDER BY entity_id, at, id")).all()
    por_estudio: dict[int, list[tuple[datetime, str]]] = {}
    for fila in filas:
        cambios = json.loads(fila.changes) if isinstance(fila.changes, str) else (fila.changes or {})
        transicion = cambios.get("status") if isinstance(cambios, dict) else None
        if isinstance(transicion, (list, tuple)) and len(transicion) == 2:
            por_estudio.setdefault(fila.entity_id, []).append((_momento(fila.at), str(transicion[1])))
    return por_estudio


def cargar_fact_estado_bio(session, centros_por_estudio: dict[int, int | None]) -> int:
    cargadas = 0
    for estudio_id, eventos in _eventos_por_estudio(session).items():
        for indice, (entrada, estado) in enumerate(eventos):
            if estado not in ESTADOS_BIO:
                continue
            salida = eventos[indice + 1][0] if indice + 1 < len(eventos) else None
            session.add(FactEstadoModel(
                entidad="estudio", entidad_origen_id=estudio_id, estado=estado,
                fecha_id=fecha_id(dia_argentina(entrada)), centro_id=centros_por_estudio.get(estudio_id),
                entrada=entrada.replace(tzinfo=None),
                salida=salida.replace(tzinfo=None) if salida else None,
                horas=(salida - entrada).total_seconds() / 3600 if salida else None))
            cargadas += 1
    return cargadas
