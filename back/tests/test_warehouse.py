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


def test_sin_login_da_401(http):
    assert http.get("/api/indicadores/remuestreo-por-centro").status_code == 401


def test_paciente_da_403(http):
    assert http.get("/api/indicadores/remuestreo-por-centro", headers=login(http, 2)).status_code == 403


def test_gerente_ve_remuestreo_por_centro(http):
    respuesta = http.get("/api/indicadores/remuestreo-por-centro", headers=login(http, 1))
    assert respuesta.status_code == 200
    primero = respuesta.json()[0]
    assert (primero["nombre"], primero["total"], primero["descartadas"], primero["porcentaje"]) == ("Centro Norte", 2, 1, 50.0)


def test_filtro_por_provincia(http):
    respuesta = http.get("/api/indicadores/remuestreo-por-centro", params={"provincia": "Córdoba"},
                         headers=login(http, 1))
    assert [fila["nombre"] for fila in respuesta.json()] == ["Centro Sur"]


def test_filtro_por_fechas(http):
    respuesta = http.get("/api/indicadores/remuestreo-por-centro",
                         params={"desde": "2026-12-10", "hasta": "2026-12-10"}, headers=login(http, 1))
    assert [fila["nombre"] for fila in respuesta.json()] == ["Centro Sur"]


def test_desde_posterior_a_hasta_da_422(http):
    respuesta = http.get("/api/indicadores/resumen", params={"desde": "2026-12-10", "hasta": "2026-12-09"},
                         headers=login(http, 1))
    assert respuesta.status_code == 422


def test_resumen(http):
    respuesta = http.get("/api/indicadores/resumen", headers=login(http, 1))
    # Cada área suma sus números al resumen: acá se miran los de logística.
    datos = respuesta.json()
    assert (datos["muestras"], datos["tasa_remuestreo"]) == (3, 33.3)
