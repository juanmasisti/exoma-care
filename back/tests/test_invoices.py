from datetime import UTC, date, datetime
import pytest
from test_payment_checkout import checkout, run
from test_study_request_repository import engine, session, repo, PATIENT, ADMIN
from app.domain.entities.invoice import FacturaEmitida
from app.infrastructure.database.invoice_models import InvoiceModel
from app.infrastructure.external_services.errors import ExternalServiceError
from app.infrastructure.invoice_pdf import pesos
from app.infrastructure.repositories.sqlalchemy_invoice_repository import SqlAlchemyInvoiceRepository
from app.infrastructure.repositories.sqlalchemy_patient_repository import SQLAlchemyPatientRepository
from app.use_cases.invoices import EmitirFactura


class FakeIssuer:
    def __init__(self, fail=False):
        self.fail, self.sent = fail, []
        self.pdf_bytes = b"%PDF-afip-sdk"  # None: Afip SDK falla

    async def pdf(self, data):
        if self.pdf_bytes is None:
            raise ExternalServiceError("Afip SDK", "No se pudo generar el PDF de la factura.", 502)
        return self.pdf_bytes

    async def emitir(self, datos):
        self.sent.append(datos)
        if self.fail:
            raise ExternalServiceError("ARCA", "ARCA no autorizó la factura.", 502)
        return FacturaEmitida(tipo=11, punto_venta=1, numero=16739, cae="86481115343268",
                              vencimiento_cae=date(2026, 12, 11))


@pytest.fixture
def billed(checkout, session):
    service, study_id = checkout
    issuer = FakeIssuer()
    service.invoices = EmitirFactura(SqlAlchemyInvoiceRepository(session), issuer, SQLAlchemyPatientRepository(session))
    return service, study_id, issuer, session


def pay_cash(service, study_id):
    quote = run(service.quote(study_id, PATIENT, 'efectivo'))
    attempt = run(service.start(study_id, PATIENT, quote['id'], 'efectivo', 'key'))
    return run(service.confirm_cash(study_id, ADMIN, attempt['id'], quote['ars_cents']))


def invoices(session):
    return session.query(InvoiceModel).all()


def test_cash_payment_issues_invoice_with_cae(billed):
    service, study_id, issuer, session = billed
    pay_cash(service, study_id)
    [invoice] = invoices(session)
    assert (invoice.status, invoice.numero, invoice.cae) == ("emitida", 16739, "86481115343268")
    assert invoice.amount_ars_cents == 50000000
    assert issuer.sent[0].dni == "45000001" and issuer.sent[0].importe_ars_cents == 50000000


def test_same_payment_is_not_invoiced_twice(billed):
    service, study_id, issuer, session = billed
    pay_cash(service, study_id)
    invoice = invoices(session)[0]
    again = run(service.invoices.por_pago(study_id=study_id, patient_id=1, operation_id=invoice.operation_id,
                                          ars_cents=50000000, pagado_el=datetime.now(UTC)))
    assert again.id == invoice.id
    assert len(issuer.sent) == 1 and len(invoices(session)) == 1


def test_zero_amount_is_not_invoiced(billed):
    service, study_id, issuer, session = billed
    result = run(service.invoices.por_pago(study_id=study_id, patient_id=1, operation_id=1,
                                           ars_cents=0, pagado_el=datetime.now(UTC)))
    assert result is None and issuer.sent == [] and invoices(session) == []


def test_arca_failure_keeps_payment_confirmed(billed, repo):
    service, study_id, issuer, session = billed
    issuer.fail = True
    assert pay_cash(service, study_id)['status'] == 'confirmado'
    assert repo.get_study(study_id).status == 'pagado'
    [invoice] = invoices(session)
    assert invoice.status == "error" and invoice.cae is None


def test_service_date_uses_argentina_time(billed):
    service, study_id, issuer, session = billed
    issuer.fail = True
    pay_cash(service, study_id)
    issuer.fail = False
    # 22 h del 1/12 en Argentina ya es 2/12 en UTC.
    run(service.invoices.por_pago(study_id=study_id, patient_id=1, operation_id=invoices(session)[0].operation_id,
                                  ars_cents=50000000, pagado_el=datetime(2026, 12, 2, 1, 0, tzinfo=UTC)))
    assert issuer.sent[-1].fecha_servicio == date(2026, 12, 1)
    assert invoices(session)[0].status == "emitida"


def test_issue_date_is_today_in_argentina(billed, monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            # 01:00 UTC del 3/12 es todavía 2/12 en Argentina.
            return datetime(2026, 12, 3, 1, 0, tzinfo=UTC).astimezone(tz)
    monkeypatch.setattr("app.use_cases.invoices.datetime", FixedClock)
    service, study_id, issuer, session = billed
    pay_cash(service, study_id)
    assert issuer.sent[0].fecha_emision == date(2026, 12, 2)


def test_naive_date_from_sqlite_is_read_as_utc(billed):
    service, study_id, issuer, session = billed
    issuer.fail = True
    pay_cash(service, study_id)
    issuer.fail = False
    run(service.invoices.por_pago(study_id=study_id, patient_id=1, operation_id=invoices(session)[0].operation_id,
                                  ars_cents=50000000, pagado_el=datetime(2026, 12, 2, 1, 0)))
    assert issuer.sent[-1].fecha_servicio == date(2026, 12, 1)


@pytest.mark.parametrize("token,environment,billing", [
    (None, "dev", False),
    ("token-demo", "prod", False),
    ("token-demo", "dev", True),
])
def test_billing_is_wired_only_with_token_in_dev(monkeypatch, session, token, environment, billing):
    from app.api import payment_dependencies
    from app.config import Settings
    settings = Settings(_env_file=None, afip_access_token=token, afip_environment=environment)
    monkeypatch.setattr(payment_dependencies, "get_settings", lambda: settings)
    # Doble del emisor: la prueba no construye el cliente real de Afip SDK.
    monkeypatch.setattr(payment_dependencies, "AfipSdkInvoiceIssuer", lambda *args: FakeIssuer())
    service = payment_dependencies.get_payment_checkout(session, None, None)
    assert (service.invoices is not None) == billing


def test_unexpected_invoice_error_keeps_payment_confirmed(billed, repo):
    service, study_id, issuer, session = billed
    async def broken(datos):
        raise RuntimeError("falla inesperada")
    issuer.emitir = broken
    assert pay_cash(service, study_id)['status'] == 'confirmado'
    assert repo.get_study(study_id).status == 'pagado'


@pytest.mark.parametrize("cents,text", [(50000000, "$ 500.000,00"), (123456789, "$ 1.234.567,89"), (5, "$ 0,05")])
def test_amount_uses_thousands_separator(cents, text):
    assert pesos(cents) == text
