"""Consulta del historial de auditoría con la visibilidad de cada rol (decisión 021)."""
from app.domain.entities.audit import AUDIT_VISIBILITY, AUDITED_TABLES, PATIENT_VIEW, patient_view
from app.domain.entities.logistics import SampleStatus
from app.domain.entities.user import AuthenticatedUser
from app.domain.interfaces.audit_repository import AuditRepository
from app.use_cases.extraction import SAMPLE_STAGE

# El paciente ve la muestra por etapas, como en el seguimiento (received e in_sample_set son la misma), y no
# por sus estados internos. El descarte es la etapa de remuestreo.
PATIENT_STATUS_NAMES = {"samples": {**SAMPLE_STAGE, SampleStatus.DISCARDED.value: "resample"}}


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


def _for_patient(entry: dict) -> dict | None:
    shown = patient_view(entry)
    names = PATIENT_STATUS_NAMES.get(entry["entity"])
    if shown is None or names is None:
        return shown
    shown["from_status"], shown["to_status"] = names.get(shown["from_status"]), names.get(shown["to_status"])
    return shown if shown["from_status"] != shown["to_status"] else None


class AuditService:
    def __init__(self, audit: AuditRepository):
        self.audit = audit

    def historial(self, entity: str, entity_id: int, user: AuthenticatedUser) -> tuple[str, list[dict]]:
        """Devuelve la vista que corresponde al rol y las entradas en esa vista."""
        if user.role not in AUDIT_VISIBILITY:
            raise Forbidden("Tu rol no permite ver este historial.")
        view, tables = AUDIT_VISIBILITY[user.role]
        if entity not in AUDITED_TABLES:
            raise NotFound("No hay historial para ese tipo de dato.")
        if entity not in tables:
            raise Forbidden("Tu rol no permite ver este historial.")
        if not self.audit.exists(entity, entity_id):
            raise NotFound("No existe.")
        if view == PATIENT_VIEW:
            # Ajeno o inexistente dan lo mismo: no se revela qué ids existen.
            if self.audit.owner_user_id(entity, entity_id) != user.id:
                raise NotFound("No existe.")
            # Solo la entidad pedida: si algún día una tabla del paciente tiene hijas, no se le muestran.
            return view, [shown for entry in self.audit.history(entity, entity_id)
                          if entry["entity"] == entity and (shown := _for_patient(entry))]
        return view, self.audit.history(entity, entity_id)
