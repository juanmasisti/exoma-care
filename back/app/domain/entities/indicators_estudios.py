"""Reglas de los indicadores de estudios y pagos (Tomás): etapas del embudo y medios de pago."""
from app.domain.entities.study import StudyStatus

# Embudo (pregunta 3): cada etapa incluye a los estudios que llegaron a ella o más lejos.
ETAPAS = (
    (1, "Solicitados"),
    (2, "Con presupuesto"),
    (3, "Pagados o autorizados"),
    (4, "Con turno"),
    (5, "Con extracción"),
    (6, "Enviados a secuenciar"),
    (7, "Con resultado"),
)

# Etapa máxima alcanzada según el estado actual. "rechazado" llegó al presupuesto y ahí se cortó;
# "requiere_remuestreo" ya tuvo una extracción.
ETAPA_POR_ESTADO = {
    StudyStatus.CREATED.value: 1,
    StudyStatus.PENDING_PAYMENT.value: 2,
    StudyStatus.PENDING_AUTHORIZATION.value: 2,
    StudyStatus.REJECTED.value: 2,
    StudyStatus.PAID.value: 3,
    StudyStatus.AUTHORIZED.value: 3,
    StudyStatus.APPOINTMENT_BOOKED.value: 4,
    StudyStatus.READY_FOR_PICKUP.value: 5,
    StudyStatus.RESAMPLE_REQUIRED.value: 5,
    StudyStatus.IN_TRANSIT_TO_KOREA.value: 6,
    StudyStatus.IN_BIOINFORMATICS.value: 6,
    StudyStatus.UNDER_ANALYSIS.value: 6,
    StudyStatus.RESULT_AVAILABLE.value: 7,
}

# Estados del área de estudios y pagos para fact_estado (de la solicitud a que el estudio queda habilitado).
# Los de logística y bioinformática los cargan Ivo y Camila.
ESTADOS_ESTUDIOS = frozenset({
    StudyStatus.CREATED.value, StudyStatus.PENDING_PAYMENT.value, StudyStatus.PENDING_AUTHORIZATION.value,
    StudyStatus.PAID.value, StudyStatus.AUTHORIZED.value,
})

# Medios de pago del warehouse: código -> nombre para mostrar.
MEDIOS_PAGO = {
    "efectivo": "Efectivo",
    "mercadopago": "Mercado Pago",
    "sin_cargo": "Sin cargo para el paciente",
    "obra_social": "Cubierto por la obra social",
    "simulado": "Pago registrado (sin medio)",
}
PARTICULAR = "Particular"


def etapa_alcanzada(estado: str) -> int:
    """Etapa del embudo a la que llegó un estudio; un estado desconocido cuenta como solicitado."""
    return ETAPA_POR_ESTADO.get(str(estado), 1)


def medio_de_pago(metodo: str | None) -> str:
    """Código del medio de pago de una operación; un pago viejo sin medio queda como "simulado"."""
    return metodo if metodo in MEDIOS_PAGO else "simulado"
