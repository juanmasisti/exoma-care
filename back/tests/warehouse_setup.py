"""Lo que comparten los tests del warehouse: una base operativa de juguete y el cliente HTTP."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session
from app.infrastructure.database.models import Usuario
from app.infrastructure.database.security import hash_password
from app.infrastructure.database.session import Base
from app.infrastructure.warehouse.session import get_warehouse_session
from app.main import app
from etl.__main__ import correr_etl

# Solo las columnas que lee el ETL: staging copia lo que encuentra.
ESQUEMA = [
    "CREATE TABLE patients (id INTEGER PRIMARY KEY, fecha_nacimiento DATE, dni TEXT, "
    "nombre TEXT, clinical_summary TEXT, created_by_physician_id INTEGER)",
    "CREATE TABLE users (id INTEGER PRIMARY KEY, specialty TEXT, first_name TEXT, email TEXT, password_hash TEXT)",
    "CREATE TABLE studies (id INTEGER PRIMARY KEY, patient_id INTEGER, physician_id INTEGER, "
    "created_at DATETIME, codigo_patologia TEXT, status TEXT DEFAULT 'creado', original_study_id INTEGER, "
    "resultado_diagnostico TEXT, result_json TEXT)",
    "CREATE TABLE study_pathologies (study_id INTEGER, code TEXT, name TEXT)",
    "CREATE TABLE provinces (id INTEGER PRIMARY KEY, name TEXT)",
    "CREATE TABLE extraction_centers (id INTEGER PRIMARY KEY, name TEXT, city TEXT, province_id INTEGER)",
    "CREATE TABLE appointments (id INTEGER PRIMARY KEY, center_id INTEGER, starts_at DATETIME, status TEXT, "
    "created_at DATETIME, study_id INTEGER)",
    "CREATE TABLE extraction_notices (id INTEGER PRIMARY KEY, received_at DATETIME)",
    "CREATE TABLE samples (id INTEGER PRIMARY KEY, study_id INTEGER, appointment_id INTEGER, "
    "extraction_notice_id INTEGER, volume_ml NUMERIC(5,2), status TEXT, is_current BOOLEAN)",
    "CREATE TABLE sample_events (id INTEGER PRIMARY KEY, sample_id INTEGER, to_status TEXT, at DATETIME)",
    "CREATE TABLE sample_sets (id INTEGER PRIMARY KEY, status TEXT, is_urgent BOOLEAN, created_at DATETIME, "
    "closed_at DATETIME)",
    "CREATE TABLE sample_set_items (id INTEGER PRIMARY KEY, sample_set_id INTEGER, sample_id INTEGER)",
    # Estudios y pagos (Tomás). Con alguna columna que el ETL no debe copiar (URLs, links de pago, CAE).
    "CREATE TABLE study_budgets (id INTEGER PRIMARY KEY, study_id INTEGER, total_cents INTEGER, issued_at DATETIME, "
    "payment_mode TEXT, insurer_external_id TEXT, insurer_name TEXT, coverage_percent FLOAT, insurer_cents INTEGER, "
    "patient_cents INTEGER, discount_cents INTEGER DEFAULT 0, issued_by_user_id INTEGER)",
    "CREATE TABLE coverage_requests (id INTEGER PRIMARY KEY, study_id INTEGER, insurer_external_id TEXT, status TEXT, "
    "created_at DATETIME, resolved_at DATETIME, authorize_url TEXT)",
    "CREATE TABLE financial_operations (id INTEGER PRIMARY KEY, study_id INTEGER, type TEXT, status TEXT, "
    "amount_cents INTEGER, discount_cents INTEGER DEFAULT 0, coupon_code TEXT, method TEXT, created_at DATETIME, "
    "patient_id INTEGER)",
    "CREATE TABLE coupons (id INTEGER PRIMARY KEY, code TEXT, medico_id INTEGER, patient_id INTEGER)",
    "CREATE TABLE payment_quotes (id TEXT PRIMARY KEY, ars_cents INTEGER, patient_id INTEGER)",
    "CREATE TABLE payment_attempts (id TEXT PRIMARY KEY, quote_id TEXT, operation_id INTEGER, checkout_url TEXT)",
    "CREATE TABLE provider_payments (id TEXT PRIMARY KEY, attempt_id TEXT, status TEXT, installments INTEGER)",
    "CREATE TABLE invoices (id INTEGER PRIMARY KEY, operation_id INTEGER, status TEXT, cae TEXT)",
    "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, at DATETIME, entity TEXT, entity_id INTEGER, changes JSON, "
    "actor_name TEXT)",
]

DATOS = [
    "INSERT INTO provinces VALUES (1, 'Buenos Aires'), (2, 'Córdoba')",
    "INSERT INTO extraction_centers VALUES (1, 'Centro Norte', 'La Plata', 1), (2, 'Centro Sur', 'Córdoba', 2)",
    "INSERT INTO appointments (id, center_id, starts_at, status, created_at) VALUES "
    "(1, 1, '2026-12-09 13:00:00', 'attended', '2026-12-01 12:00:00'), "
    "(2, 1, '2026-12-09 14:00:00', 'attended', '2026-12-01 12:00:00'), "
    "(3, 2, '2026-12-10 13:00:00', 'attended', '2026-12-01 12:00:00'), "
    "(4, 2, '2026-12-11 13:00:00', 'absent', '2026-12-01 12:00:00'), "
    "(5, 2, '2026-12-12 13:00:00', 'cancelled', '2026-12-01 12:00:00')",
    # 02:00 UTC del 9 es todavía el 8 en Argentina.
    "INSERT INTO extraction_notices VALUES (1, '2026-12-09 02:00:00'), (2, '2026-12-09 15:00:00'), "
    "(3, '2026-12-10 15:00:00')",
    "INSERT INTO samples VALUES (1, 1, 1, 1, 1.5, 'discarded', 0), (2, 1, 2, 2, 4, 'received', 1), "
    "(3, 2, 3, 3, 4, 'ready_for_pickup', 1)",
    # Muestra 2: 12 h esperando retiro y 6 h de viaje. El retiro es a las 00:00 del 10 en Argentina.
    "INSERT INTO sample_events VALUES (1, 1, 'discarded', '2026-12-09 02:00:00'), "
    "(2, 2, 'ready_for_pickup', '2026-12-09 15:00:00'), (3, 2, 'with_transporter', '2026-12-10 03:00:00'), "
    "(4, 2, 'received', '2026-12-10 09:00:00'), (5, 3, 'ready_for_pickup', '2026-12-10 15:00:00')",
    "INSERT INTO sample_sets VALUES (1, 'closed', 0, '2026-12-01 12:00:00', '2026-12-04 00:00:00')",
    "INSERT INTO sample_set_items VALUES (1, 1, 2), (2, 1, 3)",
]


# Estudios de bioinformática (Camila). Aparte de la base común: Juanma y Tomás cargan sus propios estudios
# y los ids chocarían. Los usa test_etl_bioinformatica con su propio fixture `origen`.
DATOS_BIOINFORMATICA = [
    # Fabry: 1 positivo y 1 negativo. Pompe: 1 positivo (reanálisis, 04 UTC = 03 en Argentina) y 1 en análisis.
    # El estudio 4 es de un bebé de 2 meses: Pompe urgente (menor de 4 meses al pedir el estudio).
    "INSERT INTO studies (id, status, codigo_patologia, original_study_id, resultado_diagnostico, created_at, "
    "patient_id) VALUES "
    "(1, 'resultado_disponible', 'FABRY', NULL, 'positivo', '2026-12-01 15:00:00', 1), "
    "(2, 'resultado_disponible', 'FABRY', NULL, 'negativo', '2026-12-02 15:00:00', 1), "
    "(3, 'en_analisis', 'POMPE', NULL, NULL, '2026-12-03 15:00:00', 1), "
    "(4, 'resultado_disponible', 'POMPE', 1, 'positivo', '2026-12-04 02:00:00', 2)",
    # La provincia de un estudio sale del centro de su último turno: el 1 en Buenos Aires y el 4 en Córdoba.
    "INSERT INTO appointments (id, center_id, starts_at, status, created_at, study_id) VALUES "
    "(6, 1, '2026-12-01 13:00:00', 'attended', '2026-11-30 12:00:00', 1), "
    "(7, 2, '2026-12-03 13:00:00', 'attended', '2026-12-02 12:00:00', 4)",
    "INSERT INTO patients (id, fecha_nacimiento, dni, nombre) VALUES (1, '1990-05-14', 'DNI-PRIVADO', 'Nombre privado'), "
    "(2, '2026-10-01', 'DNI-BEBE', 'Bebé privado')",
    "INSERT INTO study_pathologies (study_id, code, name) VALUES "
    "(1, 'FABRY', 'Fabry'), (2, 'FABRY', 'Fabry'), (3, 'POMPE', 'Pompe'), (4, 'POMPE', 'Pompe')",
    # Estudio 1: 24 h en área y 24 h en análisis (todos los cambios el mismo día UTC, sin cruzar medianoche AR).
    "INSERT INTO audit_log (id, at, entity, entity_id, changes) VALUES "
    "(1, '2026-12-01 16:00:00', 'studies', 1, '{\"status\": [\"pagado\", \"en_area_bioinformatica\"]}'), "
    "(2, '2026-12-02 16:00:00', 'studies', 1, '{\"status\": [\"en_area_bioinformatica\", \"en_analisis\"]}'), "
    "(3, '2026-12-03 16:00:00', 'studies', 1, '{\"status\": [\"en_analisis\", \"resultado_disponible\"]}'), "
    # Estudio 4 (Pompe urgente): resultado 24 h después de pedirlo.
    "(4, '2026-12-05 02:00:00', 'studies', 4, '{\"status\": [\"en_analisis\", \"resultado_disponible\"]}')",
]


def crear_origen(ruta, extra=()):
    with create_engine(f"sqlite:///{ruta}").begin() as conn:
        for sql in [*ESQUEMA, *DATOS, *extra]:
            conn.execute(text(sql))
    return create_engine(f"sqlite:///file:{ruta}?mode=ro&uri=true")


@pytest.fixture
def origen(tmp_path):
    return crear_origen(tmp_path / "operativa.db")


@pytest.fixture
def destino(tmp_path):
    return create_engine(f"sqlite:///{tmp_path / 'warehouse.db'}")


@pytest.fixture
def http(tmp_path, monkeypatch, origen, destino):
    monkeypatch.setenv("JWT_SECRET_KEY", "warehouse-test-secret-at-least-32-bytes")
    usuarios = create_engine(f"sqlite:///{tmp_path / 'usuarios.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(usuarios)
    with Session(usuarios) as session:
        for identifier, role in enumerate(["medical_manager", "patient", "super_admin"], 1):
            session.add(Usuario(id=identifier, username=f"demo{identifier}", role=role, first_name="Demo",
                                last_name="Prueba", phone="000", email=f"demo{identifier}@example.test",
                                password_hash=hash_password("warehouse-test-password")))
        session.commit()
    correr_etl(origen, destino)

    def operativa():
        with Session(usuarios) as session:
            yield session

    def warehouse():
        with Session(destino) as session:
            yield session
    app.dependency_overrides[get_database_session] = operativa
    app.dependency_overrides[get_warehouse_session] = warehouse
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def login(http, identifier):
    result = http.post("/api/auth/login", json={"email": f"demo{identifier}@example.test",
                                                "password": "warehouse-test-password"})
    return {"Authorization": "Bearer " + result.json()["access_token"]}
