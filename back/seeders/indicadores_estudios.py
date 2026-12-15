"""Estudios y pagos DEMO para los indicadores (Tomás): seis meses de solicitudes, presupuestos, coberturas y pagos.

Cada estudio sigue el circuito real (solicitud → presupuesto → cobertura o pago → turno → extracción → envío →
bioinformática → resultado) con tiempos al azar pero repetibles (semilla fija). Llega hasta donde le alcanza el
tiempo antes de hoy, así el embudo y los tiempos por etapa tienen variedad. Algunos se cortan: no pagan, la obra
social rechaza o recién se pidieron.

Escribe por la conexión y no por el ORM: así el historial (audit_log) no queda con la fecha de hoy y se cargan
los cambios de estado con las fechas del circuito, que es lo que mide el warehouse. No crea muestras: la
logística DEMO es del seeder de Ivo.

Idempotente: si ya existen las pacientes DEMO de indicadores (DNI 46000001 en adelante), no hace nada.
"""
import random
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import insert, select

from app.domain.entities.study import StudyStatus
from app.infrastructure.database.audit_models import AuditLogModel
from app.infrastructure.database.logistics_models import AppointmentModel, ExtractionCenterModel
from app.infrastructure.database.models import Paciente, Usuario
from app.infrastructure.database.invoice_models import InvoiceModel
from app.infrastructure.database.payment_models import PaymentAttemptModel, PaymentQuoteModel, ProviderPaymentModel
from app.infrastructure.database.security import hash_password
from app.infrastructure.database.session import SessionLocal
from app.infrastructure.database.study_models import (
    CouponModel, CoverageRequestModel, FinancialOperationModel, StudyBudgetModel, StudyGeneModel, StudyModel,
    StudyPathologyModel,
)

SEMILLA = 2026
ESTUDIOS = 90
MESES = 6
PRIMER_DNI = 46000001
PACIENTES = 30
ACTOR = "Sistema (DEMO indicadores)"
COTIZACION = 1150  # pesos por dólar, fija para la demo

PATOLOGIAS = [("FABRY", "Enfermedad de Fabry", "GLA"), ("POMPE", "Enfermedad de Pompe", "GAA"),
              ("MPS1", "Mucopolisacaridosis tipo I", "IDUA"), ("GAUCHER", "Enfermedad de Gaucher", "GBA"),
              ("ASMD", "ASMD", "SMPD1")]
OBRAS_SOCIALES = [("DEMO-OSDE", "OSDE", 80), ("DEMO-SWISS", "Swiss Medical", 70), ("DEMO-GALENO", "Galeno", 60),
                  ("DEMO-IOMA", "IOMA", 100), ("DEMO-PAMI", "PAMI", 100)]
MEDICOS_DEMO = [("dr.demo.indicadores1", "Julián", "Paz", "Neurología"),
                ("dra.demo.indicadores2", "Laura", "Benítez", "Pediatría"),
                ("dr.demo.indicadores3", "Martín", "Ochoa", "Cardiología")]
NOMBRES = ["Lucía", "Mateo", "Valentina", "Benjamín", "Martina", "Thiago", "Emma", "Santino", "Catalina", "Bautista"]
APELLIDOS = ["DEMO Pérez", "DEMO Gómez", "DEMO Sosa", "DEMO Rojas", "DEMO Díaz", "DEMO Molina"]


def seed(session_factory=SessionLocal, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    azar = random.Random(SEMILLA)
    with session_factory.begin() as session:
        if session.scalar(select(Paciente.id).where(Paciente.dni == str(PRIMER_DNI))) is not None:
            print("Indicadores DEMO: los estudios y pagos ya están cargados.")
            return 0
        medicos = _medicos(session)
        centros = list(session.scalars(select(ExtractionCenterModel.id).where(
            ExtractionCenterModel.name.like("Centro de extracción DEMO %")).order_by(ExtractionCenterModel.id)))
        administrativo = session.scalar(select(Usuario.id).where(Usuario.role == "lab_administrator").limit(1))
        if not centros or administrativo is None:
            print("Indicadores DEMO: faltan los centros DEMO o un administrativo; ejecutá antes users y logistics.")
            return 0
        conexion = session.connection()
        pacientes = _pacientes(conexion, azar, medicos[0], now)
        carga = _Carga(conexion, azar, now, administrativo, centros)
        con_resultado = []
        for numero in range(ESTUDIOS):
            # Algo más de pedidos en los últimos meses: la demanda crece de a poco.
            dias_atras = int(azar.random() ** 1.2 * MESES * 30) + 2
            creado = datetime.combine((now - timedelta(days=dias_atras)).date(), time(12 + azar.randint(0, 8)),
                                      UTC)
            estudio = carga.estudio(numero, azar.choice(pacientes), azar.choice(medicos), creado)
            if estudio:
                con_resultado.append(estudio)
        # Reanálisis de algunos estudios con resultado: van directo a bioinformática.
        for numero, (origen, paciente, medico, resultado) in enumerate(con_resultado[:8], ESTUDIOS):
            pedido = resultado + timedelta(days=azar.randint(5, 30))
            if pedido < now:
                carga.estudio(numero, paciente, medico, pedido, origen=origen)
        _cupones(conexion, azar, medicos)
    print(f"Indicadores DEMO: {carga.creados} estudios con presupuestos, coberturas y pagos en {MESES} meses.")
    return carga.creados


def _medicos(session) -> list[int]:
    ids = list(session.scalars(select(Usuario.id).where(Usuario.role == "treating_physician").order_by(Usuario.id)))
    for usuario, nombre, apellido, especialidad in MEDICOS_DEMO:
        existente = session.scalar(select(Usuario.id).where(Usuario.username == usuario))
        if existente is None:
            # Sin contraseña usable: son médicos para los gráficos, no cuentas para entrar.
            medico = Usuario(username=usuario, role="treating_physician", first_name=nombre, last_name=apellido,
                             phone="DEMO", email=f"{usuario}@exoma.test", password_hash=hash_password(
                                 random.SystemRandom().randbytes(16).hex()), license_number=f"DEMO-{usuario[-1]}",
                             specialty=especialidad)
            session.add(medico)
            session.flush()
            existente = medico.id
        if existente not in ids:
            ids.append(existente)
    return ids


def _pacientes(conexion, azar, medico, now) -> list[int]:
    ids = []
    for n in range(PACIENTES):
        # Edades variadas para el panel por rango de edad (de bebés a mayores de 60).
        nacimiento = (now - timedelta(days=int(azar.choice([1, 4, 9, 15, 25, 35, 48, 66]) * 365.25
                                               + azar.randint(0, 300)))).date()
        ids.append(conexion.execute(insert(Paciente.__table__).returning(Paciente.__table__.c.id).values(
            dni=str(PRIMER_DNI + n), nombre=azar.choice(NOMBRES), apellido=azar.choice(APELLIDOS),
            fecha_nacimiento=nacimiento, created_by_physician_id=medico, version=1, created_at=now,
            updated_at=now)).scalar_one())
    return ids


class _Carga:
    def __init__(self, conexion, azar, now, administrativo, centros):
        self.c, self.azar, self.now, self.admin, self.centros = conexion, azar, now, administrativo, centros
        self.creados = 0
        self.turnos = 0

    def _insertar(self, modelo, **valores):
        tabla = modelo.__table__
        if "id" in tabla.c and tabla.c.id.type.python_type is int:
            return self.c.execute(insert(tabla).returning(tabla.c.id).values(**valores)).scalar_one()
        self.c.execute(insert(tabla).values(**valores))
        return valores.get("id")

    def _despues(self, momento, minimo, maximo):
        return momento + timedelta(hours=self.azar.randint(minimo * 24, maximo * 24))

    def estudio(self, numero, paciente, medico, creado, origen=None):
        """Carga un estudio y lo avanza mientras le alcance el tiempo. Devuelve (id, paciente, médico, resultado)."""
        azar, codigo = self.azar, self.azar.choices(PATOLOGIAS, weights=[5, 3, 1, 2, 1])[0]
        reanalisis = origen is not None
        estudio_id = self._insertar(StudyModel, patient_id=paciente, physician_id=medico, status="creado",
                                    created_at=creado, original_study_id=origen,
                                    include_secondary_findings=azar.random() < 0.3)
        self.creados += 1
        self._insertar(StudyPathologyModel, study_id=estudio_id, code=codigo[0], name=codigo[1])
        self._insertar(StudyGeneModel, study_id=estudio_id, symbol=codigo[2], origin="catalogo")
        historial = [(creado, None, "creado")]

        def pasar(momento, estado):
            if momento > self.now:
                return False
            historial.append((momento, historial[-1][2], estado))
            return True

        try:
            presupuestado = self._despues(creado, 0, 3)
            if azar.random() < 0.06 or presupuestado > self.now:
                return None  # recién pedido o sin presupuesto todavía
            genes = 1 + azar.randint(0, 3)
            bruto = 50000 + max(0, genes - 5) * 3000
            descuento = bruto * 30 // 100 if reanalisis else 0
            total = bruto - descuento
            obra_social = None if reanalisis or azar.random() < 0.4 else azar.choice(OBRAS_SOCIALES)
            presupuesto = dict(study_id=estudio_id, gene_count=genes, base_cents=50000, extra_genes=max(0, genes - 5),
                               extra_cents=max(0, genes - 5) * 3000, total_cents=total, currency="USD",
                               issued_by_user_id=self.admin, issued_at=presupuestado, discount_cents=descuento,
                               payment_mode="obra_social" if obra_social else "particular")
            if obra_social:
                presupuesto.update(insurer_external_id=obra_social[0], insurer_name=obra_social[1])
            else:
                presupuesto.update(coverage_percent=0, insurer_cents=0, patient_cents=total)
            presupuesto_id = self._insertar(StudyBudgetModel, **presupuesto)
            pagado = None
            if obra_social:
                pasar(presupuestado, "pendiente_autorizacion")
                resuelto = self._despues(presupuestado, 1, 6)
                rechazada = azar.random() < 0.15
                porcentaje = obra_social[2] if not rechazada else None
                self._insertar(CoverageRequestModel, budget_id=presupuesto_id, study_id=estudio_id,
                               external_id=f"DEMO-IND-{estudio_id}", insurer_external_id=obra_social[0],
                               status="pendiente" if resuelto > self.now else "rechazada" if rechazada else "autorizada",
                               authorize_url="https://demo.invalid/autorizar", reject_url="https://demo.invalid/rechazar",
                               rejection_reason="Plan sin cobertura genética (DEMO)" if rechazada else None,
                               created_at=presupuestado, resolved_at=resuelto if resuelto <= self.now else None)
                if resuelto > self.now:
                    return None
                if rechazada:
                    pasar(resuelto, "rechazado")
                    return None
                obra_social_cents = total * porcentaje // 100
                paciente_cents = total - obra_social_cents
                self.c.execute(StudyBudgetModel.__table__.update().where(
                    StudyBudgetModel.__table__.c.id == presupuesto_id).values(
                    coverage_percent=porcentaje, insurer_cents=obra_social_cents, patient_cents=paciente_cents))
                self._insertar(FinancialOperationModel, study_id=estudio_id, budget_id=presupuesto_id,
                               patient_id=paciente, type="cobertura_obra_social", status="a_cobrar",
                               amount_cents=obra_social_cents, currency="USD", insurer_external_id=obra_social[0],
                               insurer_name=obra_social[1], created_by_user_id=self.admin, created_at=resuelto)
                if paciente_cents == 0:
                    pasar(resuelto, "autorizado")
                    pagado = resuelto
                else:
                    pasar(resuelto, "pendiente_pago")
                    presupuestado = resuelto
            else:
                paciente_cents = total
                pasar(presupuestado, "pendiente_pago")
            if pagado is None:
                pagado = self._despues(presupuestado, 0, 5)
                if azar.random() < 0.1 or pagado > self.now:
                    return None  # no pagó (todavía)
                self._pago(estudio_id, presupuesto_id, paciente, total, paciente_cents, pagado, reanalisis)
                pasar(pagado, "pagado")
            if reanalisis:
                return self._bioinformatica(estudio_id, pagado, pasar)
            turno = self._despues(pagado, 0, 4)
            if not pasar(turno, "turno_sacado"):
                return None
            extraccion = self._despues(turno, 2, 10)
            self._turno(estudio_id, turno, extraccion)
            if not pasar(extraccion, "listo_para_retirar"):
                return None
            if azar.random() < 0.07:
                pasar(self._despues(extraccion, 1, 3), "requiere_remuestreo")
                return None
            enviado = self._despues(extraccion, 3, 9)
            if not pasar(enviado, "en_viaje_a_corea"):
                return None
            resultado = self._bioinformatica(estudio_id, self._despues(enviado, 10, 20), pasar)
            return (estudio_id, paciente, medico, resultado) if resultado else None
        finally:
            self._historial(estudio_id, historial)

    def _bioinformatica(self, estudio_id, recibido, pasar):
        if not pasar(recibido, "en_area_bioinformatica"):
            return None
        analisis = self._despues(recibido, 0, 4)
        if not pasar(analisis, "en_analisis"):
            return None
        resultado = self._despues(analisis, 2, 8)
        if not pasar(resultado, "resultado_disponible"):
            return None
        self.c.execute(StudyModel.__table__.update().where(StudyModel.__table__.c.id == estudio_id).values(
            resultado_diagnostico="positivo" if self.azar.random() < 0.35 else "negativo",
            data_received_at=recibido))
        return resultado

    def _pago(self, estudio_id, presupuesto_id, paciente, total, paciente_cents, pagado, reanalisis):
        azar = self.azar
        metodo = "sin_cargo" if paciente_cents == 0 else azar.choices(["efectivo", "mercadopago"], [2, 3])[0]
        descuento = 0
        if not reanalisis and metodo != "sin_cargo" and azar.random() < 0.2:
            descuento = paciente_cents * 15 // 100  # cupón DEMO del 15 %
        neto = paciente_cents - descuento
        pesos = neto * COTIZACION
        operacion = self._insertar(
            FinancialOperationModel, study_id=estudio_id, budget_id=presupuesto_id, patient_id=paciente,
            type="cobro_paciente", status="registrada", amount_cents=neto, discount_cents=descuento,
            coupon_code=f"DEMO-IND-{estudio_id}" if descuento else None, currency="USD", method=metodo,
            created_by_user_id=self.admin, created_at=pagado)
        cotizacion = f"demo-ind-q-{estudio_id}"
        self._insertar(PaymentQuoteModel, id=cotizacion, study_id=estudio_id, budget_id=presupuesto_id,
                       patient_id=paciente, method="mercadopago" if metodo == "mercadopago" else "efectivo",
                       total_usd_cents=total, coverage_percent="0", net_usd_cents=neto, discount_usd_cents=descuento,
                       coupon_code=f"DEMO-IND-{estudio_id}" if descuento else None, rate=str(COTIZACION),
                       ars_cents=pesos, created_at=pagado, expires_at=pagado + timedelta(minutes=30))
        intento = f"demo-ind-a-{estudio_id}"
        self._insertar(PaymentAttemptModel, id=intento, quote_id=cotizacion, study_id=estudio_id,
                       created_by=self.admin, request_key=intento, method=metodo if metodo != "sin_cargo" else "efectivo",
                       status="confirmado", operation_id=operacion, confirmed_by=self.admin,
                       coupon_state="confirmado" if descuento else "sin_cupon", issues=[], created_at=pagado,
                       confirmed_at=pagado, preference_closed=True)
        if metodo == "mercadopago":
            self._insertar(ProviderPaymentModel, id=f"demo-ind-mp-{estudio_id}", attempt_id=intento, status="approved",
                           status_detail="accredited", amount_cents=pesos, currency="ARS",
                           installments=azar.choices([1, 3, 6, 12], [4, 3, 2, 1])[0], method="visa", updated_at=pagado)
        if pesos:
            error = azar.random() < 0.08
            self._insertar(InvoiceModel, study_id=estudio_id, patient_id=paciente, operation_id=operacion,
                           status="error" if error else "emitida", amount_ars_cents=pesos,
                           error="ARCA no respondió (DEMO)" if error else None, created_at=pagado,
                           issued_at=None if error else pagado)

    def _turno(self, estudio_id, sacado, dia):
        # Un horario distinto por turno DEMO: el índice único no deja dos turnos reservados en el mismo lugar y hora.
        self.turnos += 1
        empieza = datetime.combine(dia.date(), time(9 + self.turnos % 8, 15 * (self.turnos // 8 % 4)), UTC)
        self._insertar(AppointmentModel, study_id=estudio_id, center_id=self.azar.choice(self.centros),
                       starts_at=empieza, status="attended" if empieza <= self.now else "booked",
                       study_status_before=StudyStatus.PAID.value, created_at=sacado)

    def _historial(self, estudio_id, historial):
        """El último estado queda en el estudio y cada paso en audit_log con su fecha."""
        self.c.execute(StudyModel.__table__.update().where(StudyModel.__table__.c.id == estudio_id).values(
            status=historial[-1][2]))
        for momento, antes, despues in historial:
            self._insertar(AuditLogModel, at=momento, entity="studies", entity_id=estudio_id,
                           action="create" if antes is None else "update", changes={"status": [antes, despues]},
                           actor_name=ACTOR)


def _cupones(conexion, azar, medicos):
    """Cada descuento DEMO tiene su cupón repartido por un médico (pregunta 17)."""
    usados = conexion.execute(select(FinancialOperationModel.__table__.c.coupon_code,
                                     FinancialOperationModel.__table__.c.study_id).where(
        FinancialOperationModel.__table__.c.coupon_code.like("DEMO-IND-%"))).all()
    for codigo, estudio_id in usados:
        conexion.execute(insert(CouponModel.__table__).values(code=codigo, percentage=15, status="usado",
                                                               medico_id=azar.choice(medicos),
                                                               redeemed_study_id=estudio_id))
