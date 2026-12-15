import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace
import pytest
from app.domain.entities.invoice import DatosFactura, FacturaEmitida
from app.config import Settings
from app.infrastructure.external_services.arca_client import AfipSdkInvoiceIssuer, datos_plantilla
from app.infrastructure.external_services.errors import ExternalServiceError

TOKEN = "token-demo-que-no-debe-aparecer"
DATOS = DatosFactura(dni="45000001", importe_ars_cents=123456, fecha_servicio=date(2026, 12, 1),
                     fecha_emision=date(2026, 12, 3))


def issuer_with(create_next_voucher):
    afip = SimpleNamespace(ElectronicBilling=SimpleNamespace(createNextVoucher=create_next_voucher))
    return AfipSdkInvoiceIssuer(cuit=20409378472, access_token=TOKEN, punto_venta=1, afip=afip)


def test_builds_voucher_from_invoice_data():
    sent = []
    def create(data):
        sent.append(data)
        return {"CAE": "86481115343268", "CAEFchVto": "2026-12-11", "voucherNumber": 16739}
    asyncio.run(issuer_with(create).emitir(DATOS))
    data = sent[0]
    assert data["CbteTipo"] == 11 and data["Concepto"] == 2 and data["PtoVta"] == 1
    assert data["DocTipo"] == 96 and data["DocNro"] == 45000001
    assert data["ImpTotal"] == data["ImpNeto"] == 1234.56
    assert data["ImpIVA"] == data["ImpTotConc"] == data["ImpOpEx"] == data["ImpTrib"] == 0
    assert data["FchServDesde"] == data["FchServHasta"] == 20261201
    assert data["CbteFch"] == data["FchVtoPago"] == 20261203
    assert data["MonId"] == "PES" and data["MonCotiz"] == 1
    assert data["CondicionIVAReceptorId"] == 5


def test_translates_response_to_issued_invoice():
    result = asyncio.run(issuer_with(
        lambda data: {"CAE": "86481115343268", "CAEFchVto": "2026-12-11", "voucherNumber": 16739}
    ).emitir(DATOS))
    assert result == FacturaEmitida(tipo=11, punto_venta=1, numero=16739, cae="86481115343268",
                                    vencimiento_cae=date(2026, 12, 11))


def test_sdk_error_becomes_external_service_error_without_token():
    def fail(data):
        raise RuntimeError(f"401 unauthorized for {TOKEN}")
    with pytest.raises(ExternalServiceError) as error:
        asyncio.run(issuer_with(fail).emitir(DATOS))
    assert error.value.service == "ARCA"
    assert TOKEN not in str(error.value)


@pytest.mark.parametrize("response", [
    {"CAE": "86481115343268", "CAEFchVto": "2026-12-11"},
    {"CAE": "86481115343268", "CAEFchVto": "20261211", "voucherNumber": 16739},
    None,
])
def test_unexpected_response_becomes_external_service_error(response):
    with pytest.raises(ExternalServiceError):
        asyncio.run(issuer_with(lambda data: response).emitir(DATOS))


INVOICE = SimpleNamespace(numero=16739, punto_venta=1, study_id=7, cae="86481115343268",
                          vencimiento_cae=date(2026, 12, 11), amount_ars_cents=50000000,
                          # 01:00 UTC del 2/12 es todavía 1/12 en Argentina; SQLite lo devuelve sin zona.
                          created_at=datetime(2026, 12, 2, 1, 0), issued_at=datetime(2026, 12, 3, 15, 0, tzinfo=UTC))
PATIENT = {"first_name": "Ana", "last_name": "Demo", "dni": "45000001"}


def test_template_data_for_invoice_c():
    data = datos_plantilla(INVOICE, PATIENT, "efectivo", Settings(_env_file=None))
    params = data["template"]["params"]
    assert data["template"]["name"] == "invoice-c" and data["file_name"] == "factura-16739.pdf"
    assert (params["voucher_number"], params["sales_point"], params["cae"]) == (16739, 1, 86481115343268)
    assert params["issue_date"] == params["payment_due_date"] == "03/12/2026"
    assert params["billing_from"] == params["billing_to"] == "01/12/2026"
    assert params["cae_due_date"] == "11/12/2026"
    assert params["issuer_business_name"] == "Exoma Care (DEMO)"
    assert (params["receiver_name"], params["receiver_document_type"], params["receiver_document_number"]) == (
        "Ana Demo", 96, 45000001)
    assert params["receiver_iva_condition"] == "Consumidor Final" and params["sale_condition"] == "Contado"
    assert params["concept"] == 2
    assert params["items"] == [{"description": "Estudio de exoma EST-000007", "quantity": 1,
                                "unit_price": 500000.0, "subtotal": 500000.0}]
    assert params["total_amount"] == params["net_amount_taxed"] == 500000.0
    assert params["invoice_footer_note"] == "Comprobante de prueba – sin validez fiscal"


def test_mercadopago_sale_condition_is_other():
    params = datos_plantilla(INVOICE, PATIENT, "mercadopago", Settings(_env_file=None))["template"]["params"]
    assert params["sale_condition"] == "Otra"


def test_pdf_failure_is_external_service_error():
    def create_pdf(data):
        raise Exception(f"401 {TOKEN}")
    afip = SimpleNamespace(ElectronicBilling=SimpleNamespace(createPDF=create_pdf))
    issuer = AfipSdkInvoiceIssuer(cuit=20409378472, access_token=TOKEN, afip=afip)
    with pytest.raises(ExternalServiceError) as error:
        asyncio.run(issuer.pdf({}))
    assert TOKEN not in str(error.value)


def test_pdf_downloads_file_from_link(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url):
            assert url == "https://archivos.test/factura.pdf"
            return SimpleNamespace(content=b"%PDF-plantilla", raise_for_status=lambda: None)
    monkeypatch.setattr("app.infrastructure.external_services.arca_client.httpx.AsyncClient", FakeClient)
    afip = SimpleNamespace(ElectronicBilling=SimpleNamespace(
        createPDF=lambda data: {"file": "https://archivos.test/factura.pdf", "file_name": "factura.pdf"}))
    issuer = AfipSdkInvoiceIssuer(cuit=20409378472, access_token=TOKEN, afip=afip)
    assert asyncio.run(issuer.pdf({})) == b"%PDF-plantilla"
