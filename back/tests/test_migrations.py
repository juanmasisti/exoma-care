from pathlib import Path

import pytest

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import MetaData, String, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.infrastructure.database.session import Base
from app.infrastructure.database import models, catalog_models, patient_clinical_models, family_models, logistics_models, study_models, audit_models, invoice_models  # noqa: F401
from app.infrastructure.database.reconcile_legacy_bioinformatics_revision import (
    LOGISTICS_TABLES,
    TRANSPORT_TABLES,
    reconcile_legacy_bioinformatics_revision,
)


def test_migrations_match_models_and_keep_existing_data(tmp_path, monkeypatch):
    database = tmp_path / "migrations.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0001")
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(text("""INSERT INTO users
            (id, username, role, first_name, last_name, phone, email, password_hash)
            VALUES (1, 'demo', 'medical_manager', 'Demo', 'Prueba', '000',
                    'demo@example.test', 'not-a-real-password')"""))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM users")) == 1
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []
    command.downgrade(config, "0001")
    assert {"symptoms", "extraction_centers"}.isdisjoint(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM users")) == 1
    command.upgrade(config, "head")
    assert {"extraction_centers", "patient_family_records", "studies", "appointments", "samples",
            "extraction_notices", "sample_events"}.issubset(inspect(engine).get_table_names())
    engine.dispose()


def test_study_status_migration_preserves_rows_and_rejects_unknown_statuses(
    tmp_path, monkeypatch
):
    database = tmp_path / "study-status.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0016")
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO users (id, username, role, first_name, last_name, phone, email, password_hash) "
                 "VALUES (1, 'demo', 'medical_manager', 'Demo', 'Prueba', '000', 'demo@example.test', 'x')")
        )
        connection.execute(
            text("INSERT INTO patients (id, dni, nombre, apellido) VALUES (1, '45000001', 'Demo', 'Prueba')")
        )
        connection.execute(
            text("INSERT INTO studies (id, patient_id, status, created_at) "
                 "VALUES (1, 1, 'pendiente_pago', '2026-11-18')")
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT status FROM studies WHERE id = 1")) == "pendiente_pago"
        with pytest.raises(IntegrityError):
            connection.execute(
                text("INSERT INTO studies (id, patient_id, status, created_at) "
                     "VALUES (2, 1, 'estado_invalido', '2026-11-18')")
            )
    engine.dispose()


def test_appointment_indexes_from_the_migration_only_cover_booked(tmp_path, monkeypatch):
    # compare_metadata no compara el WHERE de los índices parciales: se prueba con datos.
    database = tmp_path / "appointments-migration.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_engine(f"sqlite:///{database}")
    insert = text("""INSERT INTO appointments (study_id, center_id, starts_at, status, study_status_before, created_at)
        VALUES (:study, 1, :starts, :status, 'pagado', '2026-11-01 13:00:00')""")
    slot, other_slot = "2026-11-02 13:00:00", "2026-11-02 13:15:00"
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO provinces (id, name) VALUES (1, 'DEMO')"))
        connection.execute(text("""INSERT INTO extraction_centers (id, name, address, city, province_id, latitude, longitude, active)
            VALUES (1, 'Centro DEMO', 'Calle DEMO 1', 'DEMO', 1, 0, 0, 1)"""))
        connection.execute(text("INSERT INTO users (id, username, role, first_name, last_name, phone, email, password_hash) "
                                "VALUES (1, 'demo', 'patient', 'Demo', 'Prueba', '000', 'demo@example.test', 'x')"))
        connection.execute(text("INSERT INTO patients (id, dni, nombre, apellido, usuario_id) VALUES (1, '45000001', 'Demo', 'DEMO', 1)"))
        connection.execute(text("INSERT INTO studies (id, patient_id, status, created_at) "
                                "VALUES (1, 1, 'pagado', '2026-11-01'), (2, 1, 'pagado', '2026-11-01')"))
        connection.execute(insert, {"study": 1, "starts": slot, "status": "cancelled"})
        connection.execute(insert, {"study": 1, "starts": slot, "status": "booked"})  # mismo estudio y horario que el cancelado
    # Cada índice por separado, para que falte uno u otro la prueba falle.
    for study, starts, index in ((1, other_slot, "study_id"), (2, slot, "center_id, appointments.starts_at")):
        with engine.connect() as connection, pytest.raises(IntegrityError, match=f"appointments.{index}"):
            connection.execute(insert, {"study": study, "starts": starts, "status": "booked"})
    engine.dispose()


def test_sample_index_from_the_migration_only_covers_the_current_sample(tmp_path, monkeypatch):
    database = tmp_path / "samples-migration.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_engine(f"sqlite:///{database}")
    insert = text("""INSERT INTO samples (study_id, appointment_id, extraction_notice_id, volume_ml, status, is_current)
        VALUES (1, 1, :notice, 2, :status, :current)""")
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO provinces (id, name) VALUES (1, 'DEMO')"))
        connection.execute(text("""INSERT INTO extraction_centers (id, name, address, city, province_id, latitude, longitude, active)
            VALUES (1, 'Centro DEMO', 'Calle DEMO 1', 'DEMO', 1, 0, 0, 1)"""))
        connection.execute(text("INSERT INTO users (id, username, role, first_name, last_name, phone, email, password_hash) "
                                "VALUES (1, 'demo', 'patient', 'Demo', 'Prueba', '000', 'demo@example.test', 'x')"))
        connection.execute(text("INSERT INTO patients (id, dni, nombre, apellido, usuario_id) VALUES (1, '45000001', 'Demo', 'DEMO', 1)"))
        connection.execute(text("INSERT INTO studies (id, patient_id, status, created_at) VALUES (1, 1, 'turno_sacado', '2026-11-01')"))
        connection.execute(text("""INSERT INTO appointments (id, study_id, center_id, starts_at, status, study_status_before, created_at)
            VALUES (1, 1, 1, '2026-11-02 13:00:00', 'attended', 'pagado', '2026-11-01 13:00:00')"""))
        connection.execute(text("INSERT INTO extraction_notices (id, external_id, payload, received_at) VALUES "
                                "(1, 'a', '{}', '2026-11-02'), (2, 'b', '{}', '2026-11-02'), (3, 'c', '{}', '2026-11-02'), "
                                "(4, 'd', '{}', '2026-11-02')"))
        # Dos remuestreos: varias descartadas en el historial, ninguna ocupa el lugar de la vigente.
        connection.execute(insert, {"notice": 1, "status": "discarded", "current": False})
        connection.execute(insert, {"notice": 4, "status": "discarded", "current": False})
        connection.execute(insert, {"notice": 2, "status": "ready_for_pickup", "current": True})
    with engine.connect() as connection, pytest.raises(IntegrityError, match="samples.study_id"):
        connection.execute(insert, {"notice": 3, "status": "ready_for_pickup", "current": True})
    engine.dispose()


def test_legacy_bioinformatics_database_can_be_reconciled_without_losing_schema(tmp_path):
    database = tmp_path / "legacy-bioinformatics.db"
    engine = create_engine(f"sqlite:///{database}")
    legacy_metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name not in LOGISTICS_TABLES | TRANSPORT_TABLES:
            legacy = table.to_metadata(legacy_metadata)
            if table.name == "users":
                legacy._columns.remove(legacy.c.must_change_password)
                legacy.c.username.type = String(100)
    legacy_metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        )
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES ('0011')")
        )
        assert reconcile_legacy_bioinformatics_revision(connection)

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0013"
        assert LOGISTICS_TABLES.issubset(inspect(connection).get_table_names())
        # Una base 0011 no tiene tablas posteriores a 0013, como invoices (0023)
        assert "invoices" not in inspect(connection).get_table_names()
        assert not reconcile_legacy_bioinformatics_revision(connection)
    engine.dispose()


def test_clinical_migration_preserves_legacy_patient_and_blocks_unsafe_downgrade(tmp_path, monkeypatch):
    database = tmp_path / "legacy.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0002")
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(text("""INSERT INTO users
            (id, username, role, first_name, last_name, phone, email, password_hash)
            VALUES (1, 'legacy', 'patient', 'Ana', 'Prueba', '000',
                    'legacy@example.test', 'not-a-real-password')"""))
        connection.execute(text("""INSERT INTO patients
            (id, dni, nombre, apellido, usuario_id) VALUES (1, '45000111', 'Ana', 'Prueba', 1)"""))
    command.upgrade(config, "0003")
    with engine.begin() as connection:
        legacy = connection.execute(text("SELECT dni, usuario_id, version, clinical_summary FROM patients WHERE id=1")).one()
        assert tuple(legacy) == ('45000111', 1, 1, None)
        connection.execute(text("""INSERT INTO patients
            (id, dni, nombre, apellido, usuario_id) VALUES (2, '45000222', 'Paciente', 'Pendiente', NULL)"""))
    with pytest.raises(RuntimeError, match="acceso pendiente"):
        command.downgrade(config, "0002")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM patients")) == 2
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003"
        assert "patient_clinical_revisions" in inspect(connection).get_table_names()
    engine.dispose()


def test_family_migration_keeps_existing_clinical_evidence_and_pending_account(tmp_path, monkeypatch):
    import json
    database=tmp_path / "family-migration.db"
    monkeypatch.setenv("DATABASE_URL",f"sqlite:///{database}")
    config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    command.upgrade(config,"0003")
    engine=create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(text("""INSERT INTO users
            (id,username,role,first_name,last_name,phone,email,password_hash)
            VALUES (1,'doctor','treating_physician','Demo','Prueba','000','demo@example.test','not-a-password')"""))
        connection.execute(text("""INSERT INTO patients
            (id,dni,nombre,apellido,usuario_id,clinical_summary,version)
            VALUES (1,'45000111','Ana','Prueba',NULL,'Texto clínico previo',2)"""))
        connection.execute(text("""INSERT INTO patient_clinical_revisions
            (patient_id,version,changed_by_physician_id,changed_at,snapshot)
            VALUES (1,2,1,'2026-10-31 12:00:00',:snapshot)"""),{"snapshot":json.dumps({"previous":"evidence"})})
    command.upgrade(config,"head")
    with engine.connect() as connection:
        assert tuple(connection.execute(text("SELECT usuario_id,clinical_summary,version FROM patients WHERE id=1")).one())==(None,'Texto clínico previo',2)
        assert json.loads(connection.scalar(text("SELECT snapshot FROM patient_clinical_revisions")))=={"previous":"evidence"}
        assert connection.scalar(text("SELECT count(*) FROM patient_family_records"))==0
        assert compare_metadata(MigrationContext.configure(connection),Base.metadata)==[]
    command.downgrade(config,"0003")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM patient_clinical_revisions"))==1
        assert connection.scalar(text("SELECT count(*) FROM patients"))==1
    engine.dispose()


def test_migration_history_has_one_unique_head_after_logistics_and_family_integration():
    from alembic.script import ScriptDirectory
    config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    scripts=ScriptDirectory.from_config(config)
    assert scripts.get_heads()==["0028"]
    assert scripts.get_revision("0004").path.endswith("0004_extraction_centers.py")
    assert scripts.get_revision("0005").down_revision=="0004"
    assert scripts.get_revision("0006").down_revision=="0005"
    assert scripts.get_revision("0007").path.endswith("0007_appointments.py")
    assert scripts.get_revision("0008").path.endswith("0008_samples.py")
    assert scripts.get_revision("0009").down_revision=="0008"
    assert scripts.get_revision("0010").down_revision=="0009"
    assert scripts.get_revision("0011").down_revision=="0010"
    assert scripts.get_revision("0012").down_revision=="0011"
    assert scripts.get_revision("0013").down_revision=="0012"
    assert scripts.get_revision("0014").down_revision=="0013"

    assert scripts.get_revision("0015").down_revision=="0014"
    assert scripts.get_revision("0016").down_revision=="0015"
    assert scripts.get_revision("0017").down_revision=="0016"
    assert scripts.get_revision("0018").down_revision=="0017"
    assert scripts.get_revision("0019").down_revision=="0018"
    assert scripts.get_revision("0020").down_revision=="0019"
    assert scripts.get_revision("0021").down_revision=="0020"
    assert scripts.get_revision("0022").path.endswith("0022_audit_log.py")
    assert scripts.get_revision("0022").down_revision=="0021"
    assert scripts.get_revision("0023").path.endswith("0023_invoices.py")
    assert scripts.get_revision("0023").down_revision=="0022"


ID_TABLES = ("users", "patients", "studies", "samples")


def test_ids_are_never_reused_after_deleting_the_last_row(tmp_path, monkeypatch):
    # Las claves de idempotencia de avisos usan estos ids (la referencia de Mercado Pago ya es un UUID): si SQLite
    # reutiliza el de una fila borrada, el servicio externo rechaza la clave repetida (409).
    database = tmp_path / "ids.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0025")
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(text("""INSERT INTO users
            (id, username, role, first_name, last_name, phone, email, password_hash)
            VALUES (7, 'demo', 'medical_manager', 'Demo', 'Prueba', '000', 'demo@example.test', 'x')"""))
    command.upgrade(config, "head")
    with engine.begin() as connection:
        for table in ID_TABLES:
            ddl = connection.scalar(text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:t"), {"t": table})
            assert "AUTOINCREMENT" in ddl, table
        assert "ck_studies_status_valid" in connection.scalar(text("SELECT sql FROM sqlite_master WHERE name='studies'"))
        assert connection.scalar(text("SELECT email FROM users WHERE id = 7")) == "demo@example.test"
        connection.execute(text("DELETE FROM users WHERE id = 7"))
        connection.execute(text("""INSERT INTO users (username, role, first_name, last_name, phone, email, password_hash)
            VALUES ('otra', 'medical_manager', 'Otra', 'Prueba', '000', 'otra@example.test', 'x')"""))
        assert connection.scalar(text("SELECT id FROM users WHERE username = 'otra'")) == 8
    command.downgrade(config, "0025")
    with engine.connect() as connection:
        assert "AUTOINCREMENT" not in connection.scalar(text("SELECT sql FROM sqlite_master WHERE name='users'"))
        assert connection.scalar(text("SELECT count(*) FROM users")) == 1


def test_patient_snapshot_migration_is_safe_when_column_already_exists(tmp_path, monkeypatch):
    database = tmp_path / "patient-snapshot-existing.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0027")
    engine = create_engine(f"sqlite:///{database}")
    with engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE studies ADD COLUMN patient_snapshot JSON")
        )
        connection.execute(
            text("INSERT INTO users "
                 "(id, username, role, first_name, last_name, phone, email, password_hash) "
                 "VALUES (1, 'demo', 'medical_manager', 'Demo', 'Prueba', '000', "
                 "'demo@example.test', 'x')")
        )
        connection.execute(
            text("INSERT INTO patients (id, dni, nombre, apellido) "
                 "VALUES (1, '45000001', 'Demo', 'Prueba')")
        )
        connection.execute(
            text("INSERT INTO studies (id, patient_id, status, patient_snapshot, created_at) "
                 "VALUES (1, 1, 'creado', '{\"clinical_summary\":\"Conservar\"}', "
                 "'2026-12-14 12:00:00')")
        )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0028"
        assert connection.scalar(
            text("SELECT patient_snapshot FROM studies WHERE id = 1")
        ) == '{"clinical_summary":"Conservar"}'
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    engine.dispose()


def test_tables_created_from_models_do_not_reuse_ids():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with engine.connect() as connection:
        for table in ID_TABLES:
            ddl = connection.scalar(text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:t"), {"t": table})
            assert "AUTOINCREMENT" in ddl, table
