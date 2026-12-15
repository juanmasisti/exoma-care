"""Botón "Actualizar datos": POST /api/indicadores/actualizar vuelve a correr el ETL, solo para el super admin."""
import pytest
from sqlalchemy import create_engine, text

from app.api.routes import indicators_actualizar
from app.main import app
from warehouse_setup import destino, http, login, origen  # noqa: F401  (fixtures)


@pytest.fixture
def motores(http, origen, destino):  # noqa: F811
    app.dependency_overrides[indicators_actualizar.get_origen] = lambda: origen
    app.dependency_overrides[indicators_actualizar.get_destino] = lambda: destino
    return origen, destino


def corridas(destino):  # noqa: F811
    with destino.connect() as conn:
        return conn.execute(text("SELECT status FROM etl_runs ORDER BY id")).scalars().all()


def test_solo_el_super_admin(http, motores):  # noqa: F811
    assert http.post("/api/indicadores/actualizar").status_code == 401
    assert http.post("/api/indicadores/actualizar", headers=login(http, 1)).status_code == 403  # gerente
    assert http.post("/api/indicadores/actualizar", headers=login(http, 2)).status_code == 403  # paciente


def test_vuelve_a_correr_el_etl_y_devuelve_la_corrida(http, motores):  # noqa: F811
    _, destino = motores
    antes = corridas(destino)  # la del fixture
    respuesta = http.post("/api/indicadores/actualizar", headers=login(http, 3))
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["status"] == "ok" and respuesta.json()["finished_at"]
    assert corridas(destino) == [*antes, "ok"]
    # Los indicadores siguen iguales: la recarga es completa, no suma filas.
    muestras = http.get("/api/indicadores/resumen", headers=login(http, 1)).json()["muestras"]
    assert muestras == 3


def test_si_el_etl_falla_responde_500_y_queda_registrado(http, motores, tmp_path):  # noqa: F811
    _, destino = motores
    vacia = create_engine(f"sqlite:///{tmp_path / 'vacia.db'}")  # sin las tablas de la operativa
    app.dependency_overrides[indicators_actualizar.get_origen] = lambda: vacia
    respuesta = http.post("/api/indicadores/actualizar", headers=login(http, 3))
    assert respuesta.status_code == 500
    assert "No se pudieron actualizar los datos" in respuesta.json()["detail"]
    assert corridas(destino)[-1] == "error"


def test_dos_a_la_vez_no(http, motores):  # noqa: F811
    assert indicators_actualizar._corriendo.acquire(blocking=False)
    try:
        assert http.post("/api/indicadores/actualizar", headers=login(http, 3)).status_code == 409
    finally:
        indicators_actualizar._corriendo.release()
