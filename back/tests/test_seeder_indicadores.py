"""Seeder DEMO de estudios y pagos para los indicadores (Tomás)."""
from datetime import UTC, datetime

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.infrastructure.database.audit_models import AuditLogModel
from app.infrastructure.database.logistics_models import ExtractionCenterModel, ProvinceModel
from app.infrastructure.database.models import Usuario
from app.infrastructure.database.session import Base
from app.infrastructure.database.study_models import FinancialOperationModel, StudyModel
from seeders import indicadores_estudios

NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)


def test_carga_seis_meses_de_estudios_y_es_idempotente(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'seed.db'}")
    Base.metadata.create_all(engine)
    fabrica = sessionmaker(engine, expire_on_commit=False)
    with fabrica.begin() as session:
        session.add(Usuario(id=1, username="admin", role="lab_administrator", first_name="A", last_name="B",
                            phone="0", email="admin@example.test", password_hash="x"))
        session.add(ProvinceModel(id=1, name="Buenos Aires"))
        session.flush()
        session.add(ExtractionCenterModel(name="Centro de extracción DEMO La Plata 1", address="Calle", city="La Plata",
                                          province_id=1, latitude=-34.9, longitude=-57.9))

    creados = indicadores_estudios.seed(fabrica, now=NOW)
    assert creados > indicadores_estudios.ESTUDIOS
    assert indicadores_estudios.seed(fabrica, now=NOW) == 0

    with fabrica() as session:
        estados = set(session.scalars(select(StudyModel.status)))
        # Llegan hasta distintas etapas: hay embudo y tiempos por etapa para mostrar.
        assert {"rechazado", "pendiente_pago", "turno_sacado", "resultado_disponible"} <= {str(e.value) for e in estados}
        assert session.scalar(select(func.count()).select_from(StudyModel).where(
            StudyModel.original_study_id.is_not(None))) > 0
        metodos = set(session.scalars(select(FinancialOperationModel.method).where(
            FinancialOperationModel.type == "cobro_paciente")))
        assert {"efectivo", "mercadopago"} <= metodos
        # El historial queda con las fechas del circuito, no con la de hoy.
        primero = session.scalar(select(func.min(AuditLogModel.at)).where(AuditLogModel.entity == "studies"))
        assert (NOW - primero.replace(tzinfo=UTC)).days > 90
