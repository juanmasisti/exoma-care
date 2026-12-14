from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.warehouse.session import WarehouseBase


class EtlRunModel(WarehouseBase):
    """Una fila por cada corrida del ETL."""
    __tablename__ = "etl_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))  # running, ok o error
    detail: Mapped[str | None] = mapped_column(Text)  # filas cargadas o el error


class DimFechaModel(WarehouseBase):
    __tablename__ = "dim_fecha"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)  # 20261208
    fecha: Mapped[date] = mapped_column(Date, unique=True)
    anio: Mapped[int] = mapped_column(Integer)
    trimestre: Mapped[int] = mapped_column(Integer)
    mes: Mapped[int] = mapped_column(Integer)
    nombre_mes: Mapped[str] = mapped_column(String(15))
    dia_semana: Mapped[str] = mapped_column(String(15))


class DimCentroModel(WarehouseBase):
    __tablename__ = "dim_centro"

    id: Mapped[int] = mapped_column(primary_key=True)
    centro_origen_id: Mapped[int] = mapped_column(Integer, unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    ciudad: Mapped[str] = mapped_column(String(100))
    provincia: Mapped[str] = mapped_column(String(60))


class FactMuestraModel(WarehouseBase):
    """Una fila por muestra extraída."""
    __tablename__ = "fact_muestra"

    id: Mapped[int] = mapped_column(primary_key=True)
    muestra_origen_id: Mapped[int] = mapped_column(Integer, unique=True)
    fecha_id: Mapped[int] = mapped_column(ForeignKey("dim_fecha.id"))
    centro_id: Mapped[int] = mapped_column(ForeignKey("dim_centro.id"))
    estado: Mapped[str] = mapped_column(String(30))
    descartada: Mapped[bool] = mapped_column(Boolean)
    volumen_ml: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class FactEstadoModel(WarehouseBase):
    """Una fila por cada estado por el que pasó una muestra o un estudio."""
    __tablename__ = "fact_estado"

    id: Mapped[int] = mapped_column(primary_key=True)
    entidad: Mapped[str] = mapped_column(String(10))  # muestra o estudio
    entidad_origen_id: Mapped[int] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String(40))
    fecha_id: Mapped[int] = mapped_column(ForeignKey("dim_fecha.id"))  # día en que entró al estado
    centro_id: Mapped[int | None] = mapped_column(ForeignKey("dim_centro.id"))
    entrada: Mapped[datetime] = mapped_column(DateTime)
    salida: Mapped[datetime | None] = mapped_column(DateTime)  # None: sigue en ese estado
    horas: Mapped[float | None] = mapped_column(Float)


class DimPacienteModel(WarehouseBase):
    """Perfil demográfico compartido; no representa una persona identificable."""
    __tablename__ = "dim_paciente"
    __table_args__ = (UniqueConstraint("rango_edad", "provincia", name="uq_dim_paciente_perfil"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rango_edad: Mapped[str] = mapped_column(String(30))
    orden_edad: Mapped[int] = mapped_column(Integer)
    provincia: Mapped[str] = mapped_column(String(60))


class DimMedicoModel(WarehouseBase):
    """Médico solicitante seudonimizado; el identificador permite vincularlo al origen."""
    __tablename__ = "dim_medico"

    id: Mapped[int] = mapped_column(primary_key=True)
    medico_origen_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    etiqueta: Mapped[str] = mapped_column(String(80))
    especialidad: Mapped[str] = mapped_column(String(100))


class DimPatologiaModel(WarehouseBase):
    """Patologías efectivamente solicitadas, identificadas por su código Apigen."""
    __tablename__ = "dim_patologia"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(100), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
