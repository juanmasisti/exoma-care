"""Contrato de las dimensiones clínicas, sin depender de las próximas facts/paneles."""
from datetime import date
import hashlib

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.infrastructure.warehouse.models import DimMedicoModel, DimPacienteModel, DimPatologiaModel
from etl.__main__ import correr_etl
from etl.dimensions_clinica import cargar_dimensiones_clinicas, rango_edad
from etl.facts_logistica import dia_argentina
from warehouse_setup import crear_origen, destino  # noqa: F401


@pytest.fixture
def clinico(tmp_path):
    ruta = tmp_path / "clinica.db"
    origen = crear_origen(ruta)
    engine = create_engine(f"sqlite:///{ruta}")
    with engine.begin() as c:
        c.execute(text("INSERT INTO users VALUES (10, 'Genética', 'Nombre privado', 'correo privado', 'hash privado')"))
        c.execute(text("INSERT INTO patients VALUES "
                       "(1, '2008-12-09', 'DNI privado', 'Nombre privado', 'Historia privada', 99), "
                       "(2, NULL, 'Otro DNI', 'Otro nombre', 'Otra historia', 99), "
                       "(3, '2000-01-01', 'DNI3', 'Nombre3', 'Historia3', 99)"))
        c.execute(text("INSERT INTO studies (id, patient_id, physician_id, created_at, codigo_patologia) VALUES "
                       "(1, 1, 10, '2026-12-09 02:00:00', 'DIAGNOSTICO_NO_ES_DEMANDA'), "
                       "(2, 1, 10, '2026-12-09 03:00:00', NULL), "
                       "(3, 2, NULL, '2026-12-10 15:00:00', 'DIAGNOSTICO_SIN_PEDIDO'), "
                       "(4, 3, 10, '2024-01-01 02:00:00', NULL), "
                       "(5, 999, 77, '2026-12-10 15:00:00', NULL)"))
        c.execute(text("INSERT INTO study_pathologies VALUES "
                       "(1, 'FABRY', 'Fabry antiguo'), (1, 'POMPE', 'Pompe'), "
                       "(2, 'FABRY', 'Enfermedad de Fabry'), "
                       "(2, 'OTRO', 'Enfermedad de Fabry')"))
    engine.dispose()
    yield origen, ruta
    origen.dispose()


def cargar_contextos(origen, destino):
    correr_etl(origen, destino)
    # El contexto normalmente se consume en la misma corrida, antes de cargar facts.
    # Se recalcula en una transacción aislada para verificar la interfaz pública.
    with Session(destino) as s:
        for tabla in (DimPacienteModel, DimMedicoModel, DimPatologiaModel):
            s.execute(tabla.__table__.delete())
        contextos = cargar_dimensiones_clinicas(s)
        perfiles = {p.id: p.rango_edad for p in s.scalars(select(DimPacienteModel))}
        medicos = {m.id: m.medico_origen_id for m in s.scalars(select(DimMedicoModel))}
        patologias = {p.id: p.codigo for p in s.scalars(select(DimPatologiaModel))}
        return contextos, perfiles, medicos, patologias


@pytest.mark.parametrize(('nacimiento', 'dia', 'esperado'), [
    ('2020-12-10', date(2026, 12, 9), '0-5'),
    ('2020-12-10', date(2026, 12, 10), '6-11'),
    ('2014-12-10', date(2026, 12, 10), '12-17'),
    ('2008-12-10', date(2026, 12, 10), '18-39'),
    ('1986-12-10', date(2026, 12, 10), '40-59'),
    ('1966-12-10', date(2026, 12, 10), '60+'),
    ('2008-02-29', date(2026, 2, 28), '12-17'),
    ('2008-02-29', date(2026, 3, 1), '18-39'),
    (None, date(2026, 12, 10), 'Sin información'),
    ('no-fecha', date(2026, 12, 10), 'Sin información'),
    ('2027-01-01', date(2026, 12, 10), 'Sin información'),
])
def test_edad_cumplida_y_desconocidos(nacimiento, dia, esperado):
    assert rango_edad(nacimiento, dia) == esperado


def test_contexto_por_solicitud_y_multiples_patologias(clinico, destino):
    contextos, perfiles, medicos, patologias = cargar_contextos(clinico[0], destino)
    assert len(contextos) == 5
    assert perfiles[contextos[1].paciente_id] == '12-17'  # Todavía 8/12 en Argentina.
    assert perfiles[contextos[2].paciente_id] == '18-39'  # Mismo paciente, otro perfil temporal.
    assert contextos[2].paciente_id == contextos[4].paciente_id  # Dos pacientes, mismo perfil.
    assert contextos[1].fecha_id == 20261208
    assert medicos[contextos[1].medico_id] == 10  # No el creador del paciente (99).
    assert {patologias[k] for k in contextos[1].patologia_ids} == {'FABRY', 'POMPE'}
    assert len(contextos[2].patologia_ids) == 2  # Igual nombre, distinto código.
    assert contextos[3].patologia_ids == ()  # No convertir el resultado en demanda.
    assert medicos[contextos[3].medico_id] is None
    assert medicos[contextos[5].medico_id] == 77  # Se conserva referencia sin usuario actual.
    assert perfiles[contextos[5].paciente_id] == 'Sin información'


def test_solo_columnas_necesarias_y_sin_identidad_del_paciente(clinico, destino):
    origen, ruta = clinico
    antes = hashlib.sha256(ruta.read_bytes()).digest()
    correr_etl(origen, destino)
    assert hashlib.sha256(ruta.read_bytes()).digest() == antes
    inspector = inspect(destino)
    assert {c['name'] for c in inspector.get_columns('stg_patients')} == {'id', 'fecha_nacimiento'}
    assert {c['name'] for c in inspector.get_columns('stg_users')} == {'id', 'specialty'}
    assert {c['name'] for c in inspector.get_columns('stg_studies')} == {'id', 'patient_id', 'physician_id', 'created_at', 'status', 'original_study_id', 'resultado_diagnostico'}
    assert {c['name'] for c in inspector.get_columns('dim_paciente')} == {'id', 'rango_edad', 'orden_edad', 'provincia'}
    with destino.connect() as c:
        assert c.execute(text('SELECT DISTINCT provincia FROM dim_paciente')).scalars().all() == ['Sin información']
        assert c.execute(text('SELECT nombre FROM dim_patologia WHERE codigo = :codigo'), {'codigo': 'FABRY'}).scalar_one() == 'Enfermedad de Fabry'
        assert c.execute(text('SELECT COUNT(*) FROM dim_fecha WHERE id = 20231231')).scalar_one() == 1


def test_recarga_repetible_sin_duplicados(clinico, destino):
    primero = correr_etl(clinico[0], destino)
    segundo = correr_etl(clinico[0], destino)
    assert primero == segundo
    assert {k: primero[k] for k in ('fact_muestra', 'dim_paciente', 'dim_medico', 'dim_patologia')} == {
        'fact_muestra': 3, 'dim_paciente': 7, 'dim_medico': 3, 'dim_patologia': 3}
    with destino.connect() as c:
        assert c.execute(text('SELECT status FROM etl_runs ORDER BY id')).scalars().all() == ['ok', 'ok']


def test_fechas_con_offset_y_utc_ingenuo():
    assert dia_argentina('2026-12-09T00:30:00-03:00') == date(2026, 12, 9)
    assert dia_argentina('2026-12-09T02:30:00+00:00') == date(2026, 12, 8)
    assert dia_argentina('2026-12-09 02:30:00') == date(2026, 12, 8)
