import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError

from etl.__main__ import correr_etl
from warehouse_setup import destino, http, login, origen  # noqa: F401  (fixtures)

DATOS_PERSONALES = {"dni", "nombre_paciente", "apellido", "email", "telefono", "first_name", "last_name"}


def contar(engine, tabla):
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT COUNT(*) FROM {tabla}")).scalar()


def test_correr_dos_veces_da_lo_mismo(origen, destino):
    correr_etl(origen, destino)
    correr_etl(origen, destino)
    assert contar(destino, "fact_muestra") == 3
    assert contar(destino, "dim_centro") == 2
    assert contar(destino, "etl_runs") == 2


def test_fecha_en_hora_argentina(origen, destino):
    correr_etl(origen, destino)
    with destino.connect() as conn:
        fechas = conn.execute(text("SELECT fecha_id FROM fact_muestra ORDER BY muestra_origen_id")).scalars().all()
    assert fechas == [20261208, 20261209, 20261210]


def test_el_origen_es_solo_lectura(origen):
    with pytest.raises(OperationalError), origen.begin() as conn:
        conn.execute(text("DELETE FROM samples"))


def test_el_warehouse_no_tiene_datos_personales(origen, destino):
    correr_etl(origen, destino)
    inspector = inspect(destino)
    for tabla in inspector.get_table_names():
        if tabla.startswith("stg_"):
            continue  # staging es copia interna, nunca se expone
        columnas = {c["name"] for c in inspector.get_columns(tabla)}
        assert not columnas & DATOS_PERSONALES, tabla
