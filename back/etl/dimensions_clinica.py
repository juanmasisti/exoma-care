"""Dimensiones compartidas para demanda clínica; fact_estudio las usa con ContextoEstudio."""
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select, text

from app.domain.entities.indicators import fecha_id
from app.domain.entities.indicators_clinica import RANGOS_EDAD as CAMPOS_POR_RANGO, SIN_INFORMACION
from app.infrastructure.warehouse.models import DimMedicoModel, DimPacienteModel, DimPatologiaModel
from etl.facts_logistica import dia_argentina

# Los rangos viven en el dominio para que el ETL y los indicadores usen las mismas etiquetas.
RANGOS_EDAD = tuple(CAMPOS_POR_RANGO)


@dataclass(frozen=True)
class ContextoEstudio:
    """Claves del warehouse para una fila de fact_estudio."""

    fecha_id: int
    paciente_id: int
    medico_id: int
    patologia_ids: tuple[int, ...]


def rango_edad(nacimiento, dia_estudio: date) -> str:
    """Edad cumplida al solicitar, nunca edad al ejecutar el ETL."""
    if not nacimiento:
        return SIN_INFORMACION
    try:
        nacimiento = date.fromisoformat(str(nacimiento))
    except ValueError:
        return SIN_INFORMACION
    if nacimiento > dia_estudio:
        return SIN_INFORMACION
    edad = dia_estudio.year - nacimiento.year - (
        (dia_estudio.month, dia_estudio.day) < (nacimiento.month, nacimiento.day)
    )
    for limite, etiqueta in zip((5, 11, 17, 39, 59), RANGOS_EDAD):
        if edad <= limite:
            return etiqueta
    return "60+"


def leer_estudios_clinicos(session):
    # LEFT JOIN conserva solicitudes antiguas sin datos demográficos completos.
    # physician_id es el solicitante, no el médico que dio de alta al paciente.
    return session.execute(text(
        "SELECT s.id, s.created_at, s.physician_id, p.fecha_nacimiento "
        "FROM stg_studies s LEFT JOIN stg_patients p ON p.id = s.patient_id "
        "ORDER BY s.id"
    )).all()


def cargar_dim_paciente(session, estudios) -> dict[int, int]:
    """Devuelve estudio_origen_id -> perfil demográfico (no identidad del paciente)."""
    claves = {}
    # Perfiles fijos: permiten conservar categorías con cero solicitudes.
    for orden, rango in enumerate(RANGOS_EDAD):
        perfil = DimPacienteModel(rango_edad=rango, orden_edad=orden, provincia=SIN_INFORMACION)
        session.add(perfil)
        session.flush()
        claves[rango] = perfil.id
    return {
        e.id: claves[rango_edad(e.fecha_nacimiento, dia_argentina(e.created_at))]
        for e in estudios
    }


def cargar_dim_medico(session, estudios) -> dict[int | None, int]:
    """Incluye médicos referenciados aunque su rol actual haya cambiado."""
    desconocido = DimMedicoModel(medico_origen_id=None, etiqueta="Sin médico informado", especialidad=SIN_INFORMACION)
    session.add(desconocido)
    session.flush()
    claves = {None: desconocido.id}
    especialidades = dict(session.execute(text("SELECT id, specialty FROM stg_users")).all())
    for origen_id in sorted({e.physician_id for e in estudios if e.physician_id is not None}):
        medico = DimMedicoModel(
            medico_origen_id=origen_id,
            etiqueta=f"Médico #{origen_id}",
            especialidad=especialidades.get(origen_id) or SIN_INFORMACION,
        )
        session.add(medico)
        session.flush()
        claves[origen_id] = medico.id
    return claves


def cargar_dim_patologia(session) -> tuple[dict[str, int], dict[int, tuple[int, ...]]]:
    """Códigos de solicitud Apigen, sin usar diagnósticos posteriores como demanda."""
    # Última denominación registrada para cada código; desempate estable por estudio.
    # No se agrupa por nombre: dos códigos con igual etiqueta siguen siendo distintos.
    filas = session.execute(text(
        "SELECT p.study_id, p.code, p.name FROM stg_study_pathologies p "
        "JOIN stg_studies s ON s.id = p.study_id "
        "ORDER BY s.created_at, s.id, p.code"
    )).all()
    nombres = {}
    codigos_por_estudio = {}
    for fila in filas:
        if not fila.code or not fila.code.strip():
            raise ValueError("Una patología solicitada no tiene código")
        nombres[fila.code] = fila.name.strip() if fila.name and fila.name.strip() else fila.code
        codigos_por_estudio.setdefault(fila.study_id, set()).add(fila.code)
    claves = {}
    for codigo in sorted(nombres):
        patologia = DimPatologiaModel(codigo=codigo, nombre=nombres[codigo])
        session.add(patologia)
        session.flush()
        claves[codigo] = patologia.id
    return claves, {
        estudio_id: tuple(claves[codigo] for codigo in sorted(codigos))
        for estudio_id, codigos in codigos_por_estudio.items()
    }


def cargar_dimensiones_clinicas(session, estudios=None) -> dict[int, ContextoEstudio]:
    """Ejecutar una vez tras vaciar dimensiones; devuelve contexto para otras facts.

    Las claves sustitutas solo son válidas dentro de esta corrida. Los pedidos sin
    patologías tienen una tupla vacía: pueden ser pedidos por genes o datos históricos.
    """
    if estudios is None:
        estudios = leer_estudios_clinicos(session)
    pacientes = cargar_dim_paciente(session, estudios)
    medicos = cargar_dim_medico(session, estudios)
    _, patologias = cargar_dim_patologia(session)
    return {
        e.id: ContextoEstudio(
            fecha_id=fecha_id(dia_argentina(e.created_at)),
            paciente_id=pacientes[e.id],
            medico_id=medicos[e.physician_id],
            patologia_ids=patologias.get(e.id, ()),
        )
        for e in estudios
    }


def contar_dimensiones_clinicas(session) -> dict[str, int]:
    # Escala pequeña: el resumen verifica la carga; no cuenta pedidos como patologías.
    return {
        modelo.__tablename__: session.scalar(select(func.count()).select_from(modelo))
        for modelo in (DimPacienteModel, DimMedicoModel, DimPatologiaModel)
    }
