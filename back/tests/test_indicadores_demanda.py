"""Demanda clínica (Juanma): preguntas 2 (médicos que más derivan) y 4 (patologías por rango de edad)."""
import pytest
from sqlalchemy import create_engine, text

from app.use_cases.indicators import IndicatorsService
from etl.__main__ import correr_etl
from warehouse_setup import crear_origen, destino, http, login  # noqa: F401  (fixtures)

# Seis estudios, uno por caso:
# 1 médico 10, paciente de 36 años, Fabry y Pompe, turno en Buenos Aires.
# 2 médico 10, paciente de 11 años, Fabry, turno en Córdoba.
# 3 médico 11, sin fecha de nacimiento, "fabry" y "FABRY" (el mismo código escrito distinto). Pedido el
#   1/11 a las 02:00 UTC: en Argentina todavía es el 31/10.
# 4 médico 11, reanálisis del 1, Pompe.
# 5 sin médico informado, paciente de 11 años, Gaucher.
# 6 médico 10, pedido por genes: sin patologías.
DATOS = [
    "INSERT INTO users (id, specialty, first_name, email, password_hash) VALUES "
    "(10, 'Genética', 'Nombre privado', 'privado@x', 'hash'), (11, 'Pediatría', 'Otro', 'otro@x', 'hash')",
    "INSERT INTO patients (id, fecha_nacimiento, dni, nombre) VALUES "
    "(1, '1990-05-14', 'DNI1', 'Nombre1'), (2, '2015-01-01', 'DNI2', 'Nombre2'), (3, NULL, 'DNI3', 'Nombre3')",
    "INSERT INTO studies (id, patient_id, physician_id, created_at, original_study_id) VALUES "
    "(1, 1, 10, '2026-10-01 13:00:00', NULL), (2, 2, 10, '2026-10-05 13:00:00', NULL), "
    "(3, 3, 11, '2026-11-01 02:00:00', NULL), (4, 1, 11, '2026-11-03 13:00:00', 1), "
    "(5, 2, NULL, '2026-11-04 13:00:00', NULL), (6, 1, 10, '2026-11-10 13:00:00', NULL)",
    "INSERT INTO study_pathologies VALUES (1, 'FABRY', 'Fabry'), (1, 'POMPE', 'Pompe'), (2, 'FABRY', 'Fabry'), "
    "(3, 'fabry', 'Fabry'), (3, 'FABRY', 'Fabry'), (4, 'POMPE', 'Pompe'), (5, 'GAUCHER', 'Gaucher')",
    "INSERT INTO appointments (id, center_id, starts_at, status, created_at, study_id) VALUES "
    "(10, 1, '2026-10-06 13:00:00', 'attended', '2026-10-03 15:00:00', 1), "
    "(11, 2, '2026-10-20 13:00:00', 'booked', '2026-10-08 15:00:00', 2)",
]


@pytest.fixture
def origen(tmp_path):
    ruta = tmp_path / "operativa.db"
    crear_origen(ruta).dispose()
    with create_engine(f"sqlite:///{ruta}").begin() as conn:
        for sql in DATOS:
            conn.execute(text(sql))
    return create_engine(f"sqlite:///file:{ruta}?mode=ro&uri=true")


def get(http, ruta, **params):  # noqa: F811
    respuesta = http.get(f"/api/indicadores/{ruta}", params=params, headers=login(http, 1))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def ranking(http, **params):  # noqa: F811
    return [(f["etiqueta"], f["especialidad"], f["estudios"], f["reanalisis"])
            for f in get(http, "estudios-por-medico", **params)]


def por_edad(http, **params):  # noqa: F811
    return {f["codigo"]: {campo: valor for campo, valor in f.items() if valor and campo not in ("codigo", "nombre")}
            for f in get(http, "patologias-por-edad", **params)}


def test_solo_gerencia(http):  # noqa: F811
    for ruta in ("estudios-por-medico", "patologias-por-edad"):
        assert http.get(f"/api/indicadores/{ruta}").status_code == 401
        assert http.get(f"/api/indicadores/{ruta}", headers=login(http, 2)).status_code == 403
        assert http.get(f"/api/indicadores/{ruta}", headers=login(http, 3)).status_code == 200


def test_ranking_de_medicos_sin_nombres(http):  # noqa: F811
    # El estudio 5 no tiene médico: no entra en el ranking. Los reanálisis cuentan y se informan aparte.
    assert ranking(http) == [("Médico #10", "Genética", 3, 0), ("Médico #11", "Pediatría", 2, 1)]


def test_patologias_por_edad_sin_contar_dos_veces(http):  # noqa: F811
    filas = get(http, "patologias-por-edad")
    assert [f["codigo"] for f in filas] == ["FABRY", "POMPE", "GAUCHER"]  # la más pedida primero
    # El estudio 3 pidió "fabry" y "FABRY": cuenta una sola vez. El 1 pidió Fabry y Pompe: suma en las dos.
    assert por_edad(http) == {
        "FABRY": {"total": 3, "edad_6_11": 1, "edad_18_39": 1, "edad_sin_informacion": 1},
        "POMPE": {"total": 2, "edad_18_39": 2},
        "GAUCHER": {"total": 1, "edad_6_11": 1},
    }
    assert filas[0]["nombre"] == "Fabry"


def test_filtro_por_provincia_usa_el_centro_del_turno(http):  # noqa: F811
    assert ranking(http, provincia="Córdoba") == [("Médico #10", "Genética", 1, 0)]
    assert por_edad(http, provincia="Córdoba") == {"FABRY": {"total": 1, "edad_6_11": 1}}


def test_filtro_por_fechas_en_dia_argentino(http):  # noqa: F811
    # El estudio 3 se pidió el 31/10 en Argentina: queda fuera desde el 1/11. Empate: primero el médico 10.
    assert ranking(http, desde="2026-11-01") == [("Médico #10", "Genética", 1, 0), ("Médico #11", "Pediatría", 1, 1)]
    assert list(por_edad(http, desde="2026-11-01")) == ["GAUCHER", "POMPE"]  # empate: por nombre
    assert list(por_edad(http, hasta="2026-10-31")) == ["FABRY", "POMPE"]


def test_coincide_con_la_base_operativa(http, origen):  # noqa: F811
    with origen.connect() as conn:
        por_medico = dict(conn.execute(text(
            "SELECT physician_id, COUNT(*) FROM studies WHERE physician_id IS NOT NULL GROUP BY physician_id")).all())
        por_patologia = dict(conn.execute(text(
            "SELECT UPPER(code), COUNT(DISTINCT study_id) FROM study_pathologies GROUP BY UPPER(code)")).all())
    assert {f["etiqueta"]: f["estudios"] for f in get(http, "estudios-por-medico")} == {
        f"Médico #{medico}": cantidad for medico, cantidad in por_medico.items()}
    assert {f["codigo"]: f["total"] for f in get(http, "patologias-por-edad")} == por_patologia


def test_recargar_el_etl_no_duplica(http, origen, destino):  # noqa: F811
    antes = (get(http, "estudios-por-medico"), get(http, "patologias-por-edad"))
    correr_etl(origen, destino)
    assert (get(http, "estudios-por-medico"), get(http, "patologias-por-edad")) == antes


class RepositorioFalso:
    def __init__(self, medicos=(), patologias=()):
        self.medicos, self.patologias = list(medicos), list(patologias)

    def estudios_por_medico(self, filtros):
        return self.medicos

    def estudios_por_patologia_y_edad(self, filtros):
        return self.patologias


def test_el_ranking_muestra_los_diez_primeros():
    medicos = [{"medico_origen_id": i, "etiqueta": f"Médico #{i}", "especialidad": "Genética", "estudios": i,
                "reanalisis": 0} for i in range(1, 13)]
    filas = IndicatorsService(RepositorioFalso(medicos=medicos)).estudios_por_medico(None)
    assert [f["estudios"] for f in filas] == list(range(12, 2, -1))


def test_patologias_por_edad_muestra_las_ocho_mas_pedidas_con_todos_los_rangos():
    patologias = [{"codigo": f"P{i}", "nombre": f"Patología {i:02d}", "rango_edad": "60+", "estudios": i}
                  for i in range(1, 11)]
    filas = IndicatorsService(RepositorioFalso(patologias=patologias)).patologias_por_edad(None)
    assert [f["codigo"] for f in filas] == [f"P{i}" for i in range(10, 2, -1)]
    assert filas[0] == {"codigo": "P10", "nombre": "Patología 10", "total": 10, "edad_0_5": 0, "edad_6_11": 0,
                        "edad_12_17": 0, "edad_18_39": 0, "edad_40_59": 0, "edad_60_mas": 10,
                        "edad_sin_informacion": 0}
