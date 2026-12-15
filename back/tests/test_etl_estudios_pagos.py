"""Hechos de estudios y pagos (Tomás): fact_estudio, fact_estado de estudios, fact_pago y sus endpoints."""
import json

import pytest
from sqlalchemy import create_engine, inspect, text

from etl.__main__ import correr_etl
from warehouse_setup import crear_origen, destino, http, login  # noqa: F401  (fixtures)

# Seis estudios, uno por caso:
# 1 particular, pagado en efectivo, con resultado (20 días de punta a punta), turno en Buenos Aires.
# 2 obra social al 80 %, el paciente paga su parte por Mercado Pago en 6 cuotas, con cupón del médico 11, Córdoba.
# 3 obra social al 100 %: no paga nada el paciente.
# 4 cobertura rechazada.
# 5 recién solicitado, sin presupuesto.
# 6 reanálisis del 1, con el 30 % de descuento, pagado en efectivo.
DATOS = [
    "INSERT INTO users (id, specialty, first_name, email, password_hash) VALUES "
    "(10, 'Genética', 'Nombre privado', 'privado@x', 'hash'), (11, 'Pediatría', 'Otro', 'otro@x', 'hash')",
    "INSERT INTO patients (id, fecha_nacimiento, dni, nombre) VALUES "
    "(1, '1990-05-14', 'DNI1', 'Nombre1'), (2, '2015-01-01', 'DNI2', 'Nombre2'), (3, NULL, 'DNI3', 'Nombre3')",
    "INSERT INTO studies (id, patient_id, physician_id, created_at, status, original_study_id) VALUES "
    "(1, 1, 10, '2026-10-01 13:00:00', 'resultado_disponible', NULL), "
    "(2, 2, 10, '2026-10-05 13:00:00', 'turno_sacado', NULL), "
    "(3, 3, 10, '2026-11-02 13:00:00', 'autorizado', NULL), "
    "(4, 1, 10, '2026-11-03 13:00:00', 'rechazado', NULL), "
    "(5, 2, NULL, '2026-11-04 13:00:00', 'creado', NULL), "
    "(6, 1, 10, '2026-11-10 13:00:00', 'en_area_bioinformatica', 1)",
    "INSERT INTO study_pathologies VALUES (1, 'FABRY', 'Fabry'), (2, 'POMPE', 'Pompe'), (3, 'FABRY', 'Fabry'), "
    "(4, 'FABRY', 'Fabry'), (5, 'POMPE', 'Pompe'), (6, 'FABRY', 'Fabry')",
    # El turno de cada estudio define su provincia: centro 1 es de Buenos Aires y el 2 de Córdoba.
    "INSERT INTO appointments (id, center_id, starts_at, status, created_at, study_id) VALUES "
    "(10, 1, '2026-10-06 13:00:00', 'attended', '2026-10-03 15:00:00', 1), "
    "(11, 2, '2026-10-20 13:00:00', 'booked', '2026-10-08 15:00:00', 2)",
    "INSERT INTO study_budgets (id, study_id, total_cents, issued_at, payment_mode, insurer_external_id, insurer_name, "
    "coverage_percent, insurer_cents, patient_cents, discount_cents) VALUES "
    "(1, 1, 50000, '2026-10-02 13:00:00', 'particular', NULL, NULL, NULL, NULL, 50000, 0), "
    "(2, 2, 56000, '2026-10-06 13:00:00', 'obra_social', 'os-1', 'OSDE', 80, 44800, 11200, 0), "
    "(3, 3, 50000, '2026-11-03 13:00:00', 'obra_social', 'os-1', 'OSDE', 100, 50000, 0, 0), "
    "(4, 4, 50000, '2026-11-04 13:00:00', 'obra_social', 'os-2', 'Swiss Medical', NULL, NULL, NULL, 0), "
    "(6, 6, 35000, '2026-11-10 15:00:00', 'particular', NULL, NULL, NULL, NULL, 35000, 15000)",
    "INSERT INTO coverage_requests (id, study_id, insurer_external_id, status, created_at, resolved_at, authorize_url) "
    "VALUES (1, 2, 'os-1', 'autorizada', '2026-10-06 13:00:00', '2026-10-07 01:00:00', 'https://secreta'), "
    "(2, 3, 'os-1', 'autorizada', '2026-11-03 13:00:00', '2026-11-04 13:00:00', 'https://secreta'), "
    "(3, 4, 'os-2', 'rechazada', '2026-11-04 13:00:00', '2026-11-05 13:00:00', 'https://secreta')",
    "INSERT INTO financial_operations (id, study_id, type, status, amount_cents, discount_cents, coupon_code, method, "
    "created_at) VALUES "
    "(1, 1, 'cobro_paciente', 'registrada', 50000, 0, NULL, 'efectivo', '2026-10-03 13:00:00'), "
    "(2, 2, 'cobertura_obra_social', 'a_cobrar', 44800, 0, NULL, NULL, '2026-10-07 01:00:00'), "
    "(3, 2, 'cobro_paciente', 'registrada', 10080, 1120, 'CUPON-1', 'mercadopago', '2026-10-08 13:00:00'), "
    "(4, 3, 'cobertura_obra_social', 'a_cobrar', 50000, 0, NULL, NULL, '2026-11-04 13:00:00'), "
    "(5, 6, 'cobro_paciente', 'registrada', 35000, 0, NULL, 'efectivo', '2026-11-11 13:00:00')",
    "INSERT INTO coupons (id, code, medico_id) VALUES (1, 'CUPON-1', 11)",
    "INSERT INTO payment_quotes (id, ars_cents) VALUES ('q1', 50000000), ('q2', 10080000)",
    "INSERT INTO payment_attempts (id, quote_id, operation_id, checkout_url) VALUES "
    "('a1', 'q1', 1, NULL), ('a2', 'q2', 3, 'https://link-de-pago')",
    "INSERT INTO provider_payments (id, attempt_id, status, installments) VALUES "
    "('mp-1', 'a2', 'rejected', 1), ('mp-2', 'a2', 'approved', 6)",
    "INSERT INTO invoices (id, operation_id, status, cae) VALUES (1, 1, 'emitida', '7400'), (2, 3, 'error', NULL)",
    # Historial del estudio 1: un día en cada paso hasta el pago y resultado a los 20 días.
    "INSERT INTO audit_log (id, at, entity, entity_id, changes) VALUES "
    "(1, '2026-10-01 13:00:00', 'studies', 1, '{\"status\": [null, \"creado\"]}'), "
    "(2, '2026-10-02 13:00:00', 'studies', 1, '{\"status\": [\"creado\", \"pendiente_pago\"]}'), "
    "(3, '2026-10-03 13:00:00', 'studies', 1, '{\"status\": [\"pendiente_pago\", \"pagado\"]}'), "
    "(4, '2026-10-03 15:00:00', 'studies', 1, '{\"status\": [\"pagado\", \"turno_sacado\"]}'), "
    "(5, '2026-10-21 13:00:00', 'studies', 1, '{\"status\": [\"en_analisis\", \"resultado_disponible\"]}'), "
    "(6, '2026-10-21 14:00:00', 'studies', 1, '{\"hallazgos_secundarios\": [null, []]}'), "
    "(7, '2026-10-02 13:00:00', 'samples', 1, '{\"status\": [null, \"ready_for_pickup\"]}')",
]


@pytest.fixture
def origen(tmp_path):
    ruta = tmp_path / "operativa.db"
    crear_origen(ruta).dispose()
    with create_engine(f"sqlite:///{ruta}").begin() as conn:
        for sql in DATOS:
            conn.execute(text(sql))
    return create_engine(f"sqlite:///file:{ruta}?mode=ro&uri=true")


def filas(engine, sql):
    with engine.connect() as conn:
        return [dict(fila._mapping) for fila in conn.execute(text(sql))]


def test_carga_un_estudio_por_fila_y_un_pago_por_estudio_pagado(origen, destino):
    resumen = correr_etl(origen, destino)
    assert (resumen["fact_estudio"], resumen["fact_pago"]) == (6, 4)
    # Repetible: la segunda corrida da lo mismo.
    assert correr_etl(origen, destino) == resumen


def test_fact_estudio_tiene_etapa_cobertura_y_tiempos(origen, destino):
    correr_etl(origen, destino)
    estudios = {f["estudio_origen_id"]: f for f in filas(destino, "SELECT * FROM fact_estudio")}
    assert [estudios[i]["etapa_maxima"] for i in range(1, 7)] == [7, 4, 3, 2, 1, 6]
    assert [estudios[i]["cobertura_estado"] for i in range(1, 7)] == [
        "sin_cobertura", "autorizada", "autorizada", "rechazada", "sin_cobertura", "sin_cobertura"]
    assert estudios[1]["dias_punta_a_punta"] == 20.0 and estudios[2]["dias_punta_a_punta"] is None
    assert estudios[2]["horas_autorizacion"] == 12.0
    assert estudios[1]["horas_solicitud_a_presupuesto"] == 24.0 and estudios[1]["horas_presupuesto_a_pago"] == 24.0
    # Cubierto al 100 %: el "pago" es la autorización.
    assert estudios[3]["horas_presupuesto_a_pago"] == 24.0
    assert (estudios[6]["es_reanalisis"], estudios[6]["descuento_reanalisis_usd_cents"]) == (1, 15000)
    assert estudios[2]["es_pompe"] == 1 and estudios[1]["es_pompe"] == 0
    assert estudios[5]["presupuesto_usd_cents"] is None and estudios[5]["obra_social_id"] is None


def test_fact_estudio_usa_las_dimensiones_clinicas_y_el_centro_del_turno(origen, destino):
    correr_etl(origen, destino)
    fila = filas(destino, "SELECT p.rango_edad, m.especialidad, c.provincia FROM fact_estudio f "
                          "JOIN dim_paciente p ON p.id = f.paciente_id JOIN dim_medico m ON m.id = f.medico_id "
                          "JOIN dim_centro c ON c.id = f.centro_id WHERE f.estudio_origen_id = 2")[0]
    assert fila == {"rango_edad": "6-11", "especialidad": "Genética", "provincia": "Córdoba"}
    patologias = filas(destino, "SELECT p.codigo FROM estudio_patologia e JOIN dim_patologia p ON p.id = e.patologia_id "
                                "JOIN fact_estudio f ON f.id = e.estudio_id WHERE f.estudio_origen_id = 2")
    assert patologias == [{"codigo": "POMPE"}]


def test_fact_estado_tiene_los_pasos_de_solicitud_a_pago_con_sus_horas(origen, destino):
    correr_etl(origen, destino)
    estados = filas(destino, "SELECT estado, horas FROM fact_estado WHERE entidad = 'estudio' "
                             "AND estado NOT IN ('turno_sacado') ORDER BY entrada")
    # turno_sacado (cargado por logística) y resultado_disponible son de otras áreas; samples no es de estudios.
    assert estados == [{"estado": "creado", "horas": 24.0}, {"estado": "pendiente_pago", "horas": 24.0},
                       {"estado": "pagado", "horas": 2.0}]


def test_fact_pago_tiene_montos_cuotas_cupon_y_factura(origen, destino):
    correr_etl(origen, destino)
    pagos = {f["estudio"]: f for f in filas(destino,
             "SELECT e.estudio_origen_id AS estudio, p.*, m.codigo AS medio, o.nombre AS obra_social "
             "FROM fact_pago p JOIN fact_estudio e ON e.id = p.estudio_id "
             "JOIN dim_medio_pago m ON m.id = p.medio_pago_id JOIN dim_obra_social o ON o.id = p.obra_social_id")}
    assert set(pagos) == {1, 2, 3, 6}
    uno, dos, tres = pagos[1], pagos[2], pagos[3]
    assert (uno["medio"], uno["obra_social"], uno["cuotas"], uno["factura_estado"]) == ("efectivo", "Particular", 1, "emitida")
    assert (uno["paciente_usd_cents"], uno["paciente_ars_cents"], uno["fecha_id"]) == (50000, 50000000, 20261003)
    # Solo cuentan las cuotas del pago aprobado; el cupón queda con el médico que lo repartió.
    assert (dos["medio"], dos["obra_social"], dos["cuotas"], dos["factura_estado"]) == ("mercadopago", "OSDE", 6, "error")
    assert (dos["obra_social_usd_cents"], dos["paciente_usd_cents"], dos["descuento_cupon_usd_cents"]) == (44800, 10080, 1120)
    assert dos["medico_cupon_id"] is not None and dos["cobertura_porcentaje"] == 80.0
    assert (tres["medio"], tres["paciente_usd_cents"], tres["obra_social_usd_cents"], tres["cuotas"]) == (
        "obra_social", 0, 50000, None)


def test_no_hay_datos_personales_ni_links_en_el_warehouse(origen, destino):
    correr_etl(origen, destino)
    inspector = inspect(destino)
    prohibidas = {"dni", "nombre_paciente", "email", "password_hash", "first_name", "authorize_url",
                  "checkout_url", "cae", "coupon_code", "code"}
    for tabla in inspector.get_table_names():
        columnas = {c["name"] for c in inspector.get_columns(tabla)}
        if tabla.startswith("stg_"):
            # El staging copia solo lo necesario: sin URLs de simulación, links de pago ni CAE.
            assert not columnas & {"authorize_url", "checkout_url", "cae", "password_hash", "email"}, tabla
        else:
            assert not columnas & prohibidas, tabla
    assert json.dumps(filas(destino, "SELECT * FROM dim_medico")).find("privado") == -1


# --- Endpoints ---

def get(http, ruta, **params):  # noqa: F811
    respuesta = http.get(f"/api/indicadores/{ruta}", params=params, headers=login(http, 1))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def test_solo_gerencia(http):  # noqa: F811
    assert http.get("/api/indicadores/embudo-estudios").status_code == 401
    assert http.get("/api/indicadores/embudo-estudios", headers=login(http, 2)).status_code == 403
    assert http.get("/api/indicadores/ingresos-por-mes", headers=login(http, 3)).status_code == 200


def test_estudios_por_mes_y_por_patologia(http):  # noqa: F811
    assert [(f["mes"], f["etiqueta"], f["estudios"]) for f in get(http, "estudios-por-mes")] == [
        ("2026-10", "oct 2026", 2), ("2026-11", "nov 2026", 4)]
    assert [(f["codigo"], f["estudios"]) for f in get(http, "estudios-por-patologia")] == [("FABRY", 4), ("POMPE", 2)]
    # Por provincia: solo los estudios con turno en un centro de esa provincia.
    assert [f["codigo"] for f in get(http, "estudios-por-patologia", provincia="Córdoba")] == ["POMPE"]


def test_embudo_sin_reanalisis(http):  # noqa: F811
    embudo = get(http, "embudo-estudios")
    assert [(f["nombre"], f["estudios"]) for f in embudo] == [
        ("Solicitados", 5), ("Con presupuesto", 4), ("Pagados o autorizados", 3), ("Con turno", 2),
        ("Con extracción", 1), ("Enviados a secuenciar", 1), ("Con resultado", 1)]
    assert embudo[1]["porcentaje"] == 80.0
    assert get(http, "embudo-estudios", desde="2027-01-01") == []


def test_duracion_por_mes(http):  # noqa: F811
    assert get(http, "duracion-por-mes") == [{"mes": "2026-10", "etiqueta": "oct 2026", "dias_promedio": 20.0,
                                              "estudios": 1}]


def test_ingresos_por_mes_en_dolares_y_pesos(http):  # noqa: F811
    meses = get(http, "ingresos-por-mes")
    assert [(f["mes"], f["pagos"], f["usd_cents"], f["ars_cents"]) for f in meses] == [
        ("2026-10", 2, 50000 + 10080 + 44800, 60080000), ("2026-11", 2, 50000 + 35000, 0)]


def test_obras_sociales_y_cobertura(http):  # noqa: F811
    assert [(f["nombre"], f["pagos"]) for f in get(http, "obras-sociales")] == [("OSDE", 2), ("Particular", 2)]
    cobertura = get(http, "cobertura-por-obra-social")
    assert [(f["nombre"], f["cobertura_promedio"], f["paciente_promedio_usd_cents"]) for f in cobertura] == [
        ("OSDE", 90.0, 5040)]
    coberturas = {f["nombre"]: f for f in get(http, "coberturas")}
    assert (coberturas["OSDE"]["autorizadas"], coberturas["OSDE"]["horas_promedio"]) == (2, 18.0)
    assert (coberturas["Swiss Medical"]["rechazadas"], coberturas["Swiss Medical"]["porcentaje_rechazo"]) == (1, 100.0)


def test_medios_de_pago_y_cuotas(http):  # noqa: F811
    medios = {f["codigo"]: f["pagos"] for f in get(http, "medios-de-pago")}
    assert medios == {"efectivo": 2, "mercadopago": 1, "obra_social": 1}
    assert [(f["etiqueta"], f["pagos"]) for f in get(http, "cuotas")] == [("1 pago", 2), ("6 cuotas", 1)]


def test_cupones_ingresos_por_patologia_y_reanalisis(http):  # noqa: F811
    assert [(f["etiqueta"], f["especialidad"], f["cupones"], f["descuento_usd_cents"])
            for f in get(http, "cupones-por-medico")] == [("Médico #11", "Pediatría", 1, 1120)]
    patologias = {f["codigo"]: f for f in get(http, "ingresos-por-patologia")}
    assert (patologias["FABRY"]["pagos"], patologias["FABRY"]["usd_cents"]) == (3, 50000 + 50000 + 35000)
    assert patologias["POMPE"]["ticket_promedio_usd_cents"] == 54880
    assert get(http, "reanalisis-por-patologia") == [{"codigo": "FABRY", "nombre": "Fabry", "reanalisis": 1,
                                                      "porcentaje": 25.0}]


def test_resumen_suma_estudios_e_ingresos(http):  # noqa: F811
    resumen = get_resumen = http.get("/api/indicadores/resumen", headers=login(http, 1)).json()
    assert (resumen["estudios"], resumen["dias_punta_a_punta"]) == (6, 20.0)
    assert get_resumen["ingresos_usd_cents"] == 50000 + 10080 + 44800 + 50000 + 35000
