"""El paciente elige qué médicos de la institución, además del que lo dio de alta, acceden a su historia clínica.

Un médico con acceso ve y edita la ficha igual que el creador (también puede pedir estudios). El creador accede
siempre y no se puede quitar. Los estudios y resultados siguen limitados al médico que los pidió.
"""
from datetime import datetime

# OPEN: ficha sin creador y sin médicos elegidos, que todos los médicos ven (ver access_condition).
CREATOR, GRANTED, NONE, OPEN = "creator", "granted", "none", "open"


class PatientAccessNotFound(LookupError):
    pass


class PatientAccessConflict(ValueError):
    pass


class PatientAccessService:
    def __init__(self, access):
        self.access = access

    def _patient(self, user_id: int) -> dict:
        patient = self.access.patient_for_user(user_id)
        if patient is None:
            raise PatientAccessNotFound("Tu cuenta no tiene una ficha de paciente asociada.")
        return patient

    def list(self, user_id: int) -> list[dict]:
        patient = self._patient(user_id)
        granted = self.access.granted_ids(patient["id"])
        without_choice = OPEN if patient["created_by_physician_id"] is None and not granted else NONE
        return [{**physician, "access": CREATOR if physician["id"] == patient["created_by_physician_id"]
                 else GRANTED if physician["id"] in granted else without_choice}
                for physician in self.access.physicians()]

    def grant(self, user_id: int, physician_id: int, now: datetime) -> None:
        patient = self._patient(user_id)
        if not self.access.is_physician(physician_id):
            raise PatientAccessNotFound("El médico no existe en la institución.")
        if physician_id == patient["created_by_physician_id"]:
            return  # el creador ya accede siempre
        self.access.grant(patient["id"], physician_id, now)

    def revoke(self, user_id: int, physician_id: int) -> None:
        patient = self._patient(user_id)
        if physician_id == patient["created_by_physician_id"]:
            raise PatientAccessConflict("No podés quitarle el acceso al médico que te dio de alta.")
        self.access.revoke(patient["id"], physician_id)
