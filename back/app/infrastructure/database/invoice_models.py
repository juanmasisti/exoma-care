from datetime import UTC, date, datetime
from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint # necesito importar DateTime para poder usarlo en la columna created_at
from sqlalchemy.orm import Mapped, mapped_column #para relaciones
from app.infrastructure.database.session import Base #importo la clase Base que es la base para todos los modelos de SQLAlchemy. Session es la clase que maneja la conexión a la base de datos y las transacciones.

class InvoiceModel(Base):

    __tablename__ = "invoices"
    __table_args__ = (
        #Un pago, una factura: es el candado contra facturar dos veces el mismo pago
        UniqueConstraint("operation_id", name="uq_invoices_operation"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    operation_id: Mapped[int] = mapped_column(ForeignKey("financial_operations.id"))
    status: Mapped[str] = mapped_column(String(20))           # "pendiente" | "emitida" | "error"
    amount_ars_cents: Mapped[int] = mapped_column(BigInteger)

    # Datos que devuelve ARCA: nulos mientras la factura no se emite
    tipo: Mapped[int | None] = mapped_column(Integer)
    punto_venta: Mapped[int | None] = mapped_column(Integer)
    numero: Mapped[int | None] = mapped_column(Integer)
    cae: Mapped[str | None] = mapped_column(String(20))
    vencimiento_cae: Mapped[date | None] = mapped_column(Date)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))