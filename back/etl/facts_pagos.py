"""Hecho de pagos (Tomás): una fila por estudio pagado o cubierto, con cobertura, cupón, cuotas y factura."""
from sqlalchemy import text

from app.domain.entities.indicators_estudios import medio_de_pago
from app.infrastructure.warehouse.models import FactPagoModel
from etl.facts_estudios import Pago, dia


def _por_operacion(session, sql) -> dict[int, object]:
    return {fila.operation_id: fila for fila in session.execute(text(sql))}


def leer_presupuestos(session):
    return {fila.study_id: fila for fila in session.execute(text(
        "SELECT study_id, total_cents, payment_mode, insurer_external_id, coverage_percent, insurer_cents "
        "FROM stg_study_budgets"))}


def medicos_de_cupones(session) -> dict[str, int | None]:
    return dict(session.execute(text("SELECT code, medico_id FROM stg_coupons")).all())


def cargar_fact_pago(session, pagos: dict[int, Pago], estudios: dict[int, int], medicos_estudio: dict[int, int],
                     medicos: dict[int | None, int], obras_sociales: dict, medios: dict[str, int]) -> int:
    """`estudios`: id del estudio en la operativa -> fact_estudio.id; `medicos_estudio`: -> dim_medico.id."""
    presupuestos = leer_presupuestos(session)
    operaciones = {fila.id: fila for fila in session.execute(text(
        "SELECT id, amount_cents, discount_cents, coupon_code, method FROM stg_financial_operations"))}
    # Del intento de pago: la cotización en pesos y las cuotas que informó Mercado Pago (el pago aprobado).
    pesos = _por_operacion(session,
                           "SELECT a.operation_id, q.ars_cents FROM stg_payment_attempts a "
                           "JOIN stg_payment_quotes q ON q.id = a.quote_id WHERE a.operation_id IS NOT NULL")
    cuotas = _por_operacion(session,
                            "SELECT a.operation_id, MAX(p.installments) AS installments FROM stg_payment_attempts a "
                            "JOIN stg_provider_payments p ON p.attempt_id = a.id "
                            "WHERE a.operation_id IS NOT NULL AND p.status = 'approved' GROUP BY a.operation_id")
    facturas = _por_operacion(session, "SELECT operation_id, status FROM stg_invoices")
    cupones = medicos_de_cupones(session)
    cargadas = 0
    for estudio_origen_id, pago in pagos.items():
        presupuesto = presupuestos.get(estudio_origen_id)
        if presupuesto is None or estudio_origen_id not in estudios:
            continue
        operacion = operaciones.get(pago.operacion_id)
        medio = medio_de_pago(operacion.method) if operacion else "obra_social"
        con_obra_social = presupuesto.payment_mode == "obra_social"
        cotizacion = pesos.get(pago.operacion_id)
        informadas = cuotas.get(pago.operacion_id)
        session.add(FactPagoModel(
            estudio_id=estudios[estudio_origen_id], fecha_id=dia(pago.at),
            medico_id=medicos_estudio[estudio_origen_id],
            obra_social_id=obras_sociales[presupuesto.insurer_external_id if con_obra_social else None],
            medio_pago_id=medios[medio],
            medico_cupon_id=medicos.get(cupones.get(operacion.coupon_code)) if operacion and operacion.coupon_code
            else None,
            total_usd_cents=presupuesto.total_cents,
            obra_social_usd_cents=(presupuesto.insurer_cents or 0) if con_obra_social else 0,
            paciente_usd_cents=operacion.amount_cents if operacion else 0,
            descuento_cupon_usd_cents=(operacion.discount_cents or 0) if operacion else 0,
            cobertura_porcentaje=float(presupuesto.coverage_percent or 0) if con_obra_social else 0.0,
            paciente_ars_cents=cotizacion.ars_cents if cotizacion else None,
            cuotas=informadas.installments if informadas and informadas.installments
            else 1 if medio == "efectivo" else None,
            factura_estado=facturas[pago.operacion_id].status if pago.operacion_id in facturas else "sin_factura"))
        cargadas += 1
    return cargadas
