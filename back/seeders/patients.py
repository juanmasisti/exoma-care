from sqlalchemy import select

from app.domain.entities.roles import UserRole
from app.infrastructure.database.models import Paciente, UserModel
from app.infrastructure.database.session import SessionLocal

DEMO_PATIENT_DNI = "45000001"
# Médica DEMO que da de alta al paciente: es quien accede a su ficha (y a quien el paciente puede sumar otros).
DEMO_PHYSICIAN_USERNAME = "dra.maria.gomez"



def _demo_physician_id(session) -> int | None:
    return session.scalar(
        select(UserModel.id).where(
            UserModel.username == DEMO_PHYSICIAN_USERNAME,
            UserModel.role == UserRole.TREATING_PHYSICIAN,
        )
    )


def seed() -> int:
    with SessionLocal.begin() as session:
        patient = session.scalar(
            select(Paciente).where(Paciente.dni == DEMO_PATIENT_DNI)
        )
        if patient is not None:
            # Bases sembradas antes de registrar el creador: se completa una sola vez, sin pisar otro médico.
            if patient.created_by_physician_id is None and (physician_id := _demo_physician_id(session)):
                patient.created_by_physician_id = physician_id
                print(f"Paciente DEMO existente: DNI {DEMO_PATIENT_DNI}; se registró la médica DEMO como creadora.")
                return 1
            print(f"Paciente DEMO existente: DNI {DEMO_PATIENT_DNI}; sin cambios.")
            return 0

        account = session.scalar(
            select(UserModel).where(
                UserModel.national_id == DEMO_PATIENT_DNI,
                UserModel.role == UserRole.PATIENT,
            )
        )
        if account is None:
            print("Paciente DEMO: falta la cuenta de paciente; ejecutá users primero.")
            return 0

        physician_id = _demo_physician_id(session)
        session.add(
            Paciente(
                dni=DEMO_PATIENT_DNI,
                nombre=account.first_name,
                apellido=account.last_name,
                fecha_nacimiento=account.date_of_birth,
                telefono=account.phone,
                usuario_id=account.id,
                created_by_physician_id=physician_id,
                email=account.email,
                version=1,
            )
        )
    print(f"Paciente DEMO creado y vinculado a la cuenta {account.username}.")
    return 1
