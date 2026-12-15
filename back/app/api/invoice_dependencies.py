from fastapi import Depends
from app.api.dependencies import get_database_session
from app.infrastructure.repositories.sqlalchemy_invoice_repository import SqlAlchemyInvoiceRepository
from app.infrastructure.repositories.sqlalchemy_patient_repository import SQLAlchemyPatientRepository


def get_invoice_repository(session=Depends(get_database_session)):
    return SqlAlchemyInvoiceRepository(session)


def get_invoice_patients(session=Depends(get_database_session)):
    return SQLAlchemyPatientRepository(session)
