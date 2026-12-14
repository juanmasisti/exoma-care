import pytest
from sqlalchemy import text

from etl.__main__ import correr_etl
from warehouse_setup import DATOS_BIOINFORMATICA, crear_origen, destino, http, login  # noqa: F401  (fixtures)
from test_warehouse import contar


@pytest.fixture
def origen(tmp_path):
    """La base común más los estudios de bioinformática (fuera de la común para no chocar ids con otras áreas)."""
    return crear_origen(tmp_path / "operativa.db", DATOS_BIOINFORMATICA)


def test_resultados_por_patologia(origen, destino):
    correr_etl(origen, destino)
    correr_etl(origen, destino)  # idempotente: la recarga completa no duplica
    assert contar(destino, "fact_resultado") == 4


def test_gerente_ve_resultados_por_patologia(http):
    respuesta = http.get("/api/indicadores/resultados-por-patologia", headers=login(http, 1))
    assert respuesta.status_code == 200
    assert respuesta.json() == [
        {"codigo": "FABRY", "patologia": "Fabry", "con_resultado": 2, "positivos": 1, "porcentaje": 50.0},
        {"codigo": "POMPE", "patologia": "Pompe", "con_resultado": 1, "positivos": 1, "porcentaje": 100.0},
    ]


def test_paciente_no_ve_resultados(http):
    assert http.get("/api/indicadores/resultados-por-patologia", headers=login(http, 2)).status_code == 403


def test_sin_login_da_401(http):
    assert http.get("/api/indicadores/resultados-por-patologia").status_code == 401


def test_filtro_fechas_en_hora_argentina(http):
    # El estudio 4 se creó 04/12 02:00 UTC = 03/12 en Argentina: entra en el filtro del 03.
    respuesta = http.get("/api/indicadores/resultados-por-patologia", headers=login(http, 1),
                         params={"desde": "2026-12-03", "hasta": "2026-12-03"})
    assert respuesta.json() == [
        {"codigo": "POMPE", "patologia": "Pompe", "con_resultado": 1, "positivos": 1, "porcentaje": 100.0}]


def test_fact_estado_bio_tiempos(origen, destino):
    correr_etl(origen, destino)
    with destino.connect() as conn:
        filas = conn.execute(text(
            "SELECT estado, horas FROM fact_estado WHERE entidad = 'estudio' ORDER BY entrada")).all()
    assert [(fila.estado, fila.horas) for fila in filas] == [("en_area_bioinformatica", 24.0), ("en_analisis", 24.0)]


def test_gerente_ve_tiempos_bioinformaticos(http):
    respuesta = http.get("/api/indicadores/tiempos-bioinformaticos", headers=login(http, 1))
    assert respuesta.status_code == 200
    assert respuesta.json() == [
        {"estado": "en_area_bioinformatica", "promedio_horas": 24.0, "horas_total": 24.0, "tramos": 1},
        {"estado": "en_analisis", "promedio_horas": 24.0, "horas_total": 24.0, "tramos": 1},
    ]


def test_tiempos_bio_filtro_fechas(http):
    # La etapa en_area entró el 01/12 (ARG) y en_analisis el 02/12: el filtro del 02 deja solo la segunda.
    respuesta = http.get("/api/indicadores/tiempos-bioinformaticos", headers=login(http, 1),
                         params={"desde": "2026-12-02", "hasta": "2026-12-02"})
    assert [fila["estado"] for fila in respuesta.json()] == ["en_analisis"]


def test_paciente_no_ve_tiempos_bio(http):
    assert http.get("/api/indicadores/tiempos-bioinformaticos", headers=login(http, 2)).status_code == 403


def test_pompe_urgente_contra_el_resto(http):
    # Estudio 4: bebé de 2 meses con Pompe, resultado en 1 día. Estudio 1: Fabry, resultado en 2,04 días.
    respuesta = http.get("/api/indicadores/pompe-urgente", headers=login(http, 1))
    assert respuesta.status_code == 200
    assert respuesta.json() == [{"grupo": "Pompe urgente", "estudios": 1, "dias_promedio": 1.0},
                                {"grupo": "Resto", "estudios": 1, "dias_promedio": 2.0}]


def test_paciente_no_ve_pompe_urgente(http):
    assert http.get("/api/indicadores/pompe-urgente", headers=login(http, 2)).status_code == 403


def test_staging_no_copia_datos_personales_ni_resultados_completos(origen, destino):
    correr_etl(origen, destino)
    with destino.connect() as conn:
        pacientes = [c[1] for c in conn.execute(text("PRAGMA table_info(stg_patients)"))]
        estudios = [c[1] for c in conn.execute(text("PRAGMA table_info(stg_studies)"))]
    assert pacientes == ["id", "fecha_nacimiento"]
    assert "result_json" not in estudios and "resultado_diagnostico" in estudios


def test_provincia_por_el_centro_del_ultimo_turno(http):
    # Estudio 1 (Fabry) tuvo turno en Buenos Aires y el 4 (Pompe) en Córdoba.
    def pedir(ruta, provincia):
        return http.get(f"/api/indicadores/{ruta}", headers=login(http, 1), params={"provincia": provincia}).json()
    assert [f["codigo"] for f in pedir("resultados-por-patologia", "Córdoba")] == ["POMPE"]
    assert [f["codigo"] for f in pedir("resultados-por-patologia", "Buenos Aires")] == ["FABRY"]
    assert [f["grupo"] for f in pedir("pompe-urgente", "Córdoba")] == ["Pompe urgente"]
    assert [f["estado"] for f in pedir("tiempos-bioinformaticos", "Buenos Aires")] == [
        "en_area_bioinformatica", "en_analisis"]
    assert pedir("tiempos-bioinformaticos", "Córdoba") == []


def test_sin_resultados_ni_tramos_terminados_no_devuelve_filas_en_cero():
    # Patologías sin resultado y etapas sin tramos terminados en el período: sin fila, así el panel dice "sin datos".
    from app.domain.entities.indicators import Filtros
    from app.use_cases.indicators import IndicatorsService

    class Repositorio:
        def resultados_por_patologia(self, filtros):
            return [{"codigo": "FABRY", "patologia": "Fabry", "con_resultado": 0, "positivos": 0}]

        def tiempos_bioinformaticos(self, filtros):
            return [{"estado": "en_analisis", "promedio_horas": None, "horas_total": None, "tramos": 0}]

    servicio = IndicatorsService(Repositorio())
    assert servicio.resultados_por_patologia(Filtros()) == []
    assert servicio.tiempos_bioinformaticos(Filtros()) == []
