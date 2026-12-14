"""Dimensiones de estudios y pagos (Tomás): obra social y medio de pago.

En un archivo propio, como las clínicas de Juanma, para no pisar `dimensions.py` (compartido).
"""
from sqlalchemy import select, text

from app.domain.entities.indicators_estudios import MEDIOS_PAGO, PARTICULAR
from app.infrastructure.warehouse.models import DimMedicoModel, DimMedioPagoModel, DimObraSocialModel

SIN_INFORMACION = "Sin información"


def cargar_dim_obra_social(session) -> dict[str | None, int]:
    """Devuelve id de la obra social en la API (None = particular) -> id en el warehouse."""
    particular = DimObraSocialModel(obra_social_origen_id=None, nombre=PARTICULAR)
    session.add(particular)
    session.flush()
    claves: dict[str | None, int] = {None: particular.id}
    # El nombre más reciente de cada obra social: la API puede haberlo corregido entre presupuestos.
    filas = session.execute(text(
        "SELECT insurer_external_id, insurer_name FROM stg_study_budgets "
        "WHERE payment_mode = 'obra_social' AND insurer_external_id IS NOT NULL "
        "ORDER BY issued_at, id")).all()
    nombres = {fila.insurer_external_id: (fila.insurer_name or "").strip() or fila.insurer_external_id
               for fila in filas}
    for origen in sorted(nombres):
        obra_social = DimObraSocialModel(obra_social_origen_id=origen, nombre=nombres[origen])
        session.add(obra_social)
        session.flush()
        claves[origen] = obra_social.id
    return claves


def cargar_dim_medio_pago(session) -> dict[str, int]:
    """Todos los medios, aunque no se hayan usado: así el gráfico muestra los ceros."""
    claves = {}
    for codigo, nombre in MEDIOS_PAGO.items():
        medio = DimMedioPagoModel(codigo=codigo, nombre=nombre)
        session.add(medio)
        session.flush()
        claves[codigo] = medio.id
    return claves


def claves_medicos(session, otros_medicos) -> dict[int | None, int]:
    """Médico de la operativa -> id en dim_medico.

    dim_medico la carga Juanma con los médicos que pidieron estudios; los que solo repartieron cupones se
    suman acá con la misma etiqueta seudonimizada, para no dejar fuera a nadie en la pregunta 17.
    """
    claves = {fila.medico_origen_id: fila.id for fila in session.scalars(select(DimMedicoModel))}
    especialidades = dict(session.execute(text("SELECT id, specialty FROM stg_users")).all())
    for origen in sorted({m for m in otros_medicos if m is not None} - set(claves)):
        medico = DimMedicoModel(medico_origen_id=origen, etiqueta=f"Médico #{origen}",
                                especialidad=especialidades.get(origen) or SIN_INFORMACION)
        session.add(medico)
        session.flush()
        claves[origen] = medico.id
    return claves
