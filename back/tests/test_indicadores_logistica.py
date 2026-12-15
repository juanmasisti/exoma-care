"""Logística, pregunta 5: tiempo promedio de cada tramo de pago a envío y cuello de botella."""
import pytest
from sqlalchemy import create_engine, text

from app.use_cases.indicators import IndicatorsService
from etl.__main__ import correr_etl
from warehouse_setup import crear_origen, destino, http, login  # noqa: F401  (fixtures)

# Sobre la base de warehouse_setup (muestras 1 y 2 del estudio 1 en Buenos Aires, 3 del estudio 2 en Córdoba):
# estudio 1: pagado 24 h hasta el turno y 170 h de turno a extracción.
# estudio 2: autorizado 48 h hasta el turno; sigue con turno (tramo abierto, no cuenta).
# muestra 2: 12 h esperando retiro, 6 h de viaje (base) y acá 12 h hasta entrar al lote y 48 h hasta el envío.
# muestra 3: sigue esperando retiro (abierto). La 1 se descartó: no es una etapa.
DATOS = [
    "INSERT INTO studies (id, patient_id, physician_id, created_at) VALUES "
    "(1, NULL, NULL, '2026-11-30 13:00:00'), (2, NULL, NULL, '2026-11-30 13:00:00')",
    "UPDATE appointments SET study_id = 1 WHERE id IN (1, 2)",
    "UPDATE appointments SET study_id = 2 WHERE id = 3",
    "INSERT INTO sample_events VALUES (6, 2, 'in_sample_set', '2026-12-10 21:00:00'), "
    "(7, 2, 'in_transit_to_sequencing_lab', '2026-12-12 21:00:00')",
    "INSERT INTO audit_log (id, at, entity, entity_id, changes) VALUES "
    "(1, '2026-12-01 13:00:00', 'studies', 1, '{\"status\": [\"pendiente_pago\", \"pagado\"]}'), "
    "(2, '2026-12-02 13:00:00', 'studies', 1, '{\"status\": [\"pagado\", \"turno_sacado\"]}'), "
    "(3, '2026-12-09 15:00:00', 'studies', 1, '{\"status\": [\"turno_sacado\", \"listo_para_retirar\"]}'), "
    "(4, '2026-12-01 13:00:00', 'studies', 2, '{\"status\": [\"pendiente_autorizacion\", \"autorizado\"]}'), "
    "(5, '2026-12-03 13:00:00', 'studies', 2, '{\"status\": [\"autorizado\", \"turno_sacado\"]}')",
]


@pytest.fixture
def origen(tmp_path):
    ruta = tmp_path / "operativa.db"
    crear_origen(ruta).dispose()
    with create_engine(f"sqlite:///{ruta}").begin() as conn:
        for sql in DATOS:
            conn.execute(text(sql))
    return create_engine(f"sqlite:///file:{ruta}?mode=ro&uri=true")


def etapas(http, **params):  # noqa: F811
    respuesta = http.get("/api/indicadores/tiempos-logisticos", params=params, headers=login(http, 1))
    assert respuesta.status_code == 200, respuesta.text
    return [(f["nombre"], f["promedio_horas"], f["tramos"], f["cuello_de_botella"]) for f in respuesta.json()]


def test_carga_los_tramos_de_muestras_y_de_turnos(origen, destino):
    resumen = correr_etl(origen, destino)
    # Muestra 2: retiro, viaje, llegada y lote (el envío ya es de bioinformática). Muestra 3: espera de retiro.
    assert (resumen["fact_estado_muestras"], resumen["fact_estado_turnos"]) == (5, 2)
    assert correr_etl(origen, destino) == resumen  # recarga completa: no duplica


def test_solo_gerencia(http):  # noqa: F811
    assert http.get("/api/indicadores/tiempos-logisticos").status_code == 401
    assert http.get("/api/indicadores/tiempos-logisticos", headers=login(http, 2)).status_code == 403
    assert http.get("/api/indicadores/tiempos-logisticos", headers=login(http, 3)).status_code == 200


def test_promedio_por_etapa_en_orden_y_cuello_de_botella(http):  # noqa: F811
    assert etapas(http) == [
        ("Pago → turno", 36.0, 2, False),  # (24 + 48) / 2: pagado y autorizado son la misma etapa
        ("Turno → extracción", 170.0, 1, True),  # el turno abierto del estudio 2 no cuenta
        ("Extracción → retiro", 12.0, 1, False),  # la muestra 3 sigue esperando
        ("Retiro → llegada", 6.0, 1, False),
        ("Llegada → lote", 12.0, 1, False),
        ("Lote → envío", 48.0, 1, False),
    ]


def test_filtro_por_provincia(http):  # noqa: F811
    assert etapas(http, provincia="Córdoba") == [("Pago → turno", 48.0, 1, True)]


def test_filtro_por_fecha_de_entrada_en_hora_argentina(http):  # noqa: F811
    # El retiro de la muestra 2 fue a las 03:00 UTC del 10, es decir, a las 00:00 del 10 en Argentina.
    assert [e[0] for e in etapas(http, desde="2026-12-10")] == ["Retiro → llegada", "Llegada → lote", "Lote → envío"]
    assert [e[0] for e in etapas(http, hasta="2026-12-08")] == ["Pago → turno", "Turno → extracción"]


class RepositorioFalso:
    def __init__(self, filas):
        self.filas = filas

    def tiempos_logisticos(self, filtros):
        return self.filas


def test_sin_tramos_terminados_no_hay_filas():
    assert IndicatorsService(RepositorioFalso([])).tiempos_logisticos(None) == []
    abierto = [{"entidad": "muestra", "estado": "received", "horas_total": None, "tramos": 0}]
    assert IndicatorsService(RepositorioFalso(abierto)).tiempos_logisticos(None) == []
