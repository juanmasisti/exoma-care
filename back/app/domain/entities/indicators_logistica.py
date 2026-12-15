"""Etapas logísticas de la pregunta 5: cuánto tarda cada tramo, de pago a envío al laboratorio.

Cada etapa es el tiempo que un estudio o una muestra pasa en un estado, hasta el siguiente cambio.
El tramo de envío a resultado es de bioinformática (panel aparte).
"""
from app.domain.entities.logistics import SampleStatus
from app.domain.entities.study import StudyStatus

# (número, nombre, entidad de fact_estado, estados que la componen)
ETAPAS_LOGISTICAS = (
    (1, "Pago → turno", "estudio", (StudyStatus.PAID.value, StudyStatus.AUTHORIZED.value)),
    (2, "Turno → extracción", "estudio", (StudyStatus.APPOINTMENT_BOOKED.value,)),
    (3, "Extracción → retiro", "muestra", (SampleStatus.READY_FOR_PICKUP.value,)),
    (4, "Retiro → llegada", "muestra", (SampleStatus.WITH_TRANSPORTER.value,)),
    (5, "Llegada → lote", "muestra", (SampleStatus.RECEIVED.value,)),
    (6, "Lote → envío", "muestra", (SampleStatus.IN_SAMPLE_SET.value,)),
)

# Estados de muestra que el ETL lleva a fact_estado (los de las etapas 3 a 6).
ESTADOS_MUESTRA = tuple(estado for _, _, entidad, estados in ETAPAS_LOGISTICAS if entidad == "muestra"
                        for estado in estados)
# Estados de estudio que agrega logística; pagado y autorizado ya los carga el área de estudios.
ESTADOS_ESTUDIO_LOGISTICA = (StudyStatus.APPOINTMENT_BOOKED.value,)
