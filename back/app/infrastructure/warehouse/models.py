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


# --- Estudios y pagos (Tomás) ---

class DimObraSocialModel(WarehouseBase):
    """Obra social con la que se presupuestó el estudio; "Particular" cuando paga el paciente solo."""
    __tablename__ = "dim_obra_social"

    id: Mapped[int] = mapped_column(primary_key=True)
    obra_social_origen_id: Mapped[str | None] = mapped_column(String(64), unique=True)  # id en la API de obras sociales
    nombre: Mapped[str] = mapped_column(String(200))


class DimMedioPagoModel(WarehouseBase):
    __tablename__ = "dim_medio_pago"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)  # efectivo, mercadopago, sin_cargo, obra_social…
    nombre: Mapped[str] = mapped_column(String(60))


class FactEstudioModel(WarehouseBase):
    """Una fila por estudio: de la solicitud al pago, y hasta dónde llegó."""
    __tablename__ = "fact_estudio"

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_origen_id: Mapped[int] = mapped_column(Integer, unique=True)
    fecha_id: Mapped[int] = mapped_column(ForeignKey("dim_fecha.id"))  # día de la solicitud (hora argentina)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("dim_paciente.id"))
    medico_id: Mapped[int] = mapped_column(ForeignKey("dim_medico.id"))
    centro_id: Mapped[int | None] = mapped_column(ForeignKey("dim_centro.id"))  # centro del último turno
    obra_social_id: Mapped[int | None] = mapped_column(ForeignKey("dim_obra_social.id"))  # None: sin presupuesto
    estado_actual: Mapped[str] = mapped_column(String(40))
    etapa_maxima: Mapped[int] = mapped_column(Integer)  # 1 solicitado … 7 con resultado (embudo)
    es_reanalisis: Mapped[bool] = mapped_column(Boolean)
    es_pompe: Mapped[bool] = mapped_column(Boolean)
    presupuesto_usd_cents: Mapped[int | None] = mapped_column(Integer)
    descuento_reanalisis_usd_cents: Mapped[int] = mapped_column(Integer)
    cobertura_estado: Mapped[str] = mapped_column(String(20))  # sin_cobertura, pendiente, autorizada, rechazada
    horas_autorizacion: Mapped[float | None] = mapped_column(Float)  # pedido a la obra social → respuesta
    horas_solicitud_a_presupuesto: Mapped[float | None] = mapped_column(Float)
    horas_presupuesto_a_pago: Mapped[float | None] = mapped_column(Float)
    dias_punta_a_punta: Mapped[float | None] = mapped_column(Float)  # solicitud → resultado disponible


class EstudioPatologiaModel(WarehouseBase):
    """Puente estudio ↔ patología: un estudio puede pedir varias (dimensión de muchos valores)."""
    __tablename__ = "estudio_patologia"

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_id: Mapped[int] = mapped_column(ForeignKey("fact_estudio.id"))
    patologia_id: Mapped[int] = mapped_column(ForeignKey("dim_patologia.id"))


class FactPagoModel(WarehouseBase):
    """Una fila por estudio pagado o cubierto: montos en centavos, en dólares y en pesos."""
    __tablename__ = "fact_pago"

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_id: Mapped[int] = mapped_column(ForeignKey("fact_estudio.id"), unique=True)
    fecha_id: Mapped[int] = mapped_column(ForeignKey("dim_fecha.id"))  # día del pago o de la autorización total
    medico_id: Mapped[int] = mapped_column(ForeignKey("dim_medico.id"))  # médico solicitante
    obra_social_id: Mapped[int] = mapped_column(ForeignKey("dim_obra_social.id"))
    medio_pago_id: Mapped[int] = mapped_column(ForeignKey("dim_medio_pago.id"))
    medico_cupon_id: Mapped[int | None] = mapped_column(ForeignKey("dim_medico.id"))  # quién repartió el cupón
    total_usd_cents: Mapped[int] = mapped_column(Integer)  # presupuesto
    obra_social_usd_cents: Mapped[int] = mapped_column(Integer)
    paciente_usd_cents: Mapped[int] = mapped_column(Integer)  # lo que pagó el paciente, ya con el cupón
    descuento_cupon_usd_cents: Mapped[int] = mapped_column(Integer)
    cobertura_porcentaje: Mapped[float] = mapped_column(Float)
    paciente_ars_cents: Mapped[int | None] = mapped_column(Integer)  # None: pago anterior a la cotización en pesos
    cuotas: Mapped[int | None] = mapped_column(Integer)  # Mercado Pago; 1 en efectivo; None si no pagó el paciente
    factura_estado: Mapped[str] = mapped_column(String(20))  # emitida, error, pendiente o sin_factura
class FactResultadoModel(WarehouseBase):
    """Slice bioinformático del hecho de estudios (pregunta 20), sin depender de
    fact_estudio (Tomás) ni de dim_patologia (Juanma): una fila por estudio y patología elegida.
    estudio_origen_id es la clave para plegarlo en fact_estudio al integrar."""
    __tablename__ = "fact_resultado"
    __table_args__ = (UniqueConstraint("estudio_origen_id", "patologia_codigo", name="uq_fact_resultado_estudio_patologia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_origen_id: Mapped[int] = mapped_column(Integer)
    fecha_id: Mapped[int] = mapped_column(ForeignKey("dim_fecha.id"))  # día de alta del estudio (hora Argentina)
    patologia_codigo: Mapped[str] = mapped_column(String(100))
    patologia_nombre: Mapped[str] = mapped_column(String(200))
    estado_actual: Mapped[str] = mapped_column(String(40))
    con_resultado: Mapped[bool] = mapped_column(Boolean)
    positivo: Mapped[bool] = mapped_column(Boolean)
    es_reanalisis: Mapped[bool] = mapped_column(Boolean)
    # Pregunta 7: Pompe en menor de 4 meses (regla del dominio) y días de la solicitud al resultado.
    es_pompe_urgente: Mapped[bool] = mapped_column(Boolean, default=False)
    dias_hasta_resultado: Mapped[float | None] = mapped_column(Float)
    centro_id: Mapped[int | None] = mapped_column(ForeignKey("dim_centro.id"))  # último turno: da la provincia
