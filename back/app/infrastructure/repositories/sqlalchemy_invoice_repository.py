from sqlalchemy import select
from app.infrastructure.database.invoice_models import InvoiceModel

#Un repositorio es una clase que se encarga de manejar la persistencia de los datos de un modelo en la base de datos. 
#En este caso, el repositorio maneja los datos de las facturas (InvoiceModel) y proporciona métodos para interactuar con la base de datos.

class SqlAlchemyInvoiceRepository:
    def __init__(self, session):
        self.session = session

    def for_operation(self, operation_id):
        return self.session.scalar(
            select(InvoiceModel).where(InvoiceModel.operation_id == operation_id)
        )

    def for_study(self, study_id):
        return self.session.scalar(
            select(InvoiceModel).where(InvoiceModel.study_id == study_id)
            .order_by(InvoiceModel.id.desc())
            .limit(1)
        )

    def add(self, invoice):
        self.session.add(invoice)

    def commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()