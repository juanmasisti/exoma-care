"""Registro de auditoría: qué tablas se auditan, qué no se guarda nunca y quién ve qué (decisión 021)."""
import re

from app.domain.entities.roles import UserRole

SYSTEM_ACTOR = "Sistema"

# Lista explícita de tablas auditadas: {tabla: (tabla padre, columna que la apunta) | None}. El padre hace que
# el historial de un lote u orden del día muestre también sus ítems o paradas. Para sumar otra área alcanza con
# agregar sus tablas acá (por nombre, para no importar modelos ajenos).
AUDITED_TABLES = {
    "appointments": None,
    "extraction_notices": None,
    "samples": None,
    "daily_routes": None,
    "route_stops": ("daily_routes", "route_id"),
    "route_pickups": ("route_stops", "stop_id"),
    "sample_sets": None,
    "sample_set_items": ("sample_sets", "sample_set_id"),
    # Estudios (Tomás): el cambio de estado con su fecha alimenta los tiempos por etapa del warehouse.
    "studies": None,
}
LOGISTICS_TABLES = frozenset(AUDITED_TABLES) - {"studies"}

# Columnas que nunca se guardan, se audite la tabla que se audite: contraseñas, tokens, claves y secretos.
# Por palabra del nombre (password_hash, access_token, api_key, webhook_secret) y no por subcadena, para no tapar
# columnas legítimas como idempotency_key. Mira nombres de columna: lo que viaja dentro de un JSON no se filtra.
SENSITIVE_COLUMN = re.compile(r"(^|_)(password|token|secret|api_key)(_|$)", re.IGNORECASE)

STATUS_FIELD = "status"


def auditable_changes(changes: dict) -> dict:
    """Saca las columnas sensibles de un {campo: [anterior, nuevo]}."""
    return {field: values for field, values in changes.items() if not SENSITIVE_COLUMN.search(field)}


# PROPUESTA, a confirmar con el profesor: qué historial ve cada rol, en un solo lugar.
# "full": todo (campos, valores, quién y por qué) de las tablas indicadas.
# "patient": solo los cambios de estado, con fecha, de turnos y muestras de sus propios estudios.
# El transportista ve el historial de las órdenes del día, sus paradas y retiros (decisión 016).
FULL, PATIENT_VIEW = "full", "patient"
PATIENT_TABLES = frozenset({"appointments", "samples"})
ROUTE_TABLES = frozenset({"daily_routes", "route_stops", "route_pickups"})
AUDIT_VISIBILITY = {
    UserRole.SUPER_ADMIN: (FULL, frozenset(AUDITED_TABLES)),
    UserRole.LAB_ADMINISTRATOR: (FULL, LOGISTICS_TABLES),
    UserRole.PATIENT: (PATIENT_VIEW, PATIENT_TABLES),
    UserRole.TRANSPORTER: (FULL, ROUTE_TABLES),
}


def patient_view(entry: dict) -> dict | None:
    """Lo que ve el paciente de un registro: el cambio de estado y la fecha. None si no cambió el estado."""
    status = entry["changes"].get(STATUS_FIELD)
    if status is None:
        return None
    return {"at": entry["at"], "entity": entry["entity"], "action": entry["action"],
            "from_status": status[0], "to_status": status[1]}
