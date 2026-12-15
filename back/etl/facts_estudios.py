"""Hechos de estudios (Tomás): fact_estudio, su puente con las patologías y los estados de solicitud a pago.

Usa las dimensiones clínicas de Juanma (paciente, médico y patología) a través de `ContextoEstudio`.
La parte de bioinformática (resultado, positivo, en área y en análisis) es de Camila.
"""
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import text

from app.domain.entities.indicators import fecha_id
from app.domain.entities.indicators_estudios import ESTADOS_ESTUDIOS, etapa_alcanzada
from app.domain.entities.logistics import POMPE_PATHOLOGY_CODE, TIMEZONE
from app.domain.entities.study import StudyStatus
from app.infrastructure.warehouse.models import EstudioPatologiaModel, FactEstadoModel, FactEstudioModel


def momento(valor) -> datetime | None:
    """Fecha de la operativa (UTC, con o sin zona, objeto o texto) como datetime con zona UTC."""
    if valor is None:
        return None
    instante = valor if isinstance(valor, datetime) else datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    return instante.astimezone(UTC) if instante.tzinfo else instante.replace(tzinfo=UTC)


def dia(valor) -> int:
    """fecha_id del día en hora argentina."""
    return fecha_id(momento(valor).astimezone(TIMEZONE).date())


def horas(desde, hasta) -> float | None:
    if desde is None or hasta is None:
        return None
    return round((momento(hasta) - momento(desde)).total_seconds() / 3600, 2)


@dataclass(frozen=True)
class Pago:
    """Cuándo quedó pago o cubierto un estudio, y con qué operación (None: lo cubrió toda la obra social)."""
    at: datetime
    operacion_id: int | None


def eventos_de_estado(session) -> dict[int, list[tuple[datetime, str]]]:
    """Cambios de estado de cada estudio según audit_log, en orden: [(cuándo, estado nuevo)]."""
    filas = session.execute(text(
        "SELECT entity_id, at, changes FROM stg_audit_log WHERE entity = 'studies' ORDER BY entity_id, at, id")).all()
    por_estudio: dict[int, list[tuple[datetime, str]]] = {}
    for fila in filas:
        cambios = json.loads(fila.changes) if isinstance(fila.changes, str) else (fila.changes or {})
        estado = cambios.get("status") if isinstance(cambios, dict) else None
        if isinstance(estado, list) and len(estado) == 2 and estado[1]:
            por_estudio.setdefault(fila.entity_id, []).append((momento(fila.at), str(estado[1])))
    return por_estudio


def pagos_por_estudio(session) -> dict[int, Pago]:
    """El cobro registrado al paciente o, si no pagó nada, la autorización de la obra social."""
    pagos = {}
    for fila in session.execute(text(
            "SELECT id, study_id, created_at FROM stg_financial_operations "
            "WHERE type = 'cobro_paciente' AND status = 'registrada'")):
        pagos[fila.study_id] = Pago(momento(fila.created_at), fila.id)
    for fila in session.execute(text(
            "SELECT c.study_id, c.resolved_at FROM stg_coverage_requests c "
            "JOIN stg_study_budgets b ON b.study_id = c.study_id "
            "WHERE c.status = 'autorizada' AND c.resolved_at IS NOT NULL AND COALESCE(b.patient_cents, 0) = 0")):
        pagos.setdefault(fila.study_id, Pago(momento(fila.resolved_at), None))
    return pagos


def leer_estudios(session):
    return session.execute(text(
        "SELECT s.id, s.status, s.created_at, s.original_study_id, "
        "b.total_cents, b.issued_at, b.payment_mode, b.insurer_external_id, b.discount_cents, "
        "c.status AS cobertura, c.created_at AS cobertura_desde, c.resolved_at AS cobertura_hasta, "
        "(SELECT a.center_id FROM stg_appointments a WHERE a.study_id = s.id "
        " ORDER BY a.created_at DESC, a.id DESC LIMIT 1) AS centro_origen_id "
        "FROM stg_studies s "
        "LEFT JOIN stg_study_budgets b ON b.study_id = s.id "
        "LEFT JOIN stg_coverage_requests c ON c.study_id = s.id "
        "ORDER BY s.id")).all()


def codigos_por_estudio(session) -> dict[int, set[str]]:
    codigos: dict[int, set[str]] = {}
    for fila in session.execute(text("SELECT study_id, code FROM stg_study_pathologies")):
        codigos.setdefault(fila.study_id, set()).add(fila.code.upper())
    return codigos


def cargar_fact_estudio(session, estudios, contextos, centros: dict[int, int], obras_sociales: dict,
                        pagos: dict[int, Pago], eventos) -> dict[int, int]:
    """Una fila por estudio y sus patologías en el puente. Devuelve id del estudio en la operativa -> fact_estudio.id."""
    codigos = codigos_por_estudio(session)
    claves = {}
    for e in estudios:
        contexto = contextos[e.id]
        resultado = next((at for at, estado in eventos.get(e.id, ())
                          if estado == StudyStatus.RESULT_AVAILABLE.value), None)
        obra_social = None if e.total_cents is None else obras_sociales[
            e.insurer_external_id if e.payment_mode == "obra_social" else None]
        pago = pagos.get(e.id)
        fila = FactEstudioModel(
            estudio_origen_id=e.id, fecha_id=contexto.fecha_id, paciente_id=contexto.paciente_id,
            medico_id=contexto.medico_id, centro_id=centros.get(e.centro_origen_id),
            obra_social_id=obra_social, estado_actual=str(e.status), etapa_maxima=etapa_alcanzada(e.status),
            es_reanalisis=e.original_study_id is not None,
            es_pompe=POMPE_PATHOLOGY_CODE in codigos.get(e.id, set()),
            presupuesto_usd_cents=e.total_cents, descuento_reanalisis_usd_cents=e.discount_cents or 0,
            cobertura_estado=e.cobertura or "sin_cobertura",
            horas_autorizacion=horas(e.cobertura_desde, e.cobertura_hasta),
            horas_solicitud_a_presupuesto=horas(e.created_at, e.issued_at),
            horas_presupuesto_a_pago=horas(e.issued_at, pago.at if pago else None),
            dias_punta_a_punta=round(horas(e.created_at, resultado) / 24, 2) if resultado else None)
        session.add(fila)
        session.flush()
        claves[e.id] = fila.id
        for patologia_id in contexto.patologia_ids:
            session.add(EstudioPatologiaModel(estudio_id=fila.id, patologia_id=patologia_id))
    return claves


def cargar_fact_estado_estudios(session, eventos, centros_por_estudio: dict[int, int | None]) -> int:
    """Una fila por cada paso de un estudio por un estado de solicitud a pago, con las horas que estuvo."""
    cargadas = 0
    for estudio_id, cambios in eventos.items():
        for indice, (entrada, estado) in enumerate(cambios):
            if estado not in ESTADOS_ESTUDIOS:
                continue
            salida = cambios[indice + 1][0] if indice + 1 < len(cambios) else None
            session.add(FactEstadoModel(
                entidad="estudio", entidad_origen_id=estudio_id, estado=estado, fecha_id=dia(entrada),
                centro_id=centros_por_estudio.get(estudio_id), entrada=entrada.replace(tzinfo=None),
                salida=salida.replace(tzinfo=None) if salida else None, horas=horas(entrada, salida)))
            cargadas += 1
    return cargadas
