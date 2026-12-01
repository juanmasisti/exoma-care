import asyncio
from datetime import date
from types import SimpleNamespace
import pytest
from app.domain.entities.invoice import DatosFactura, FacturaEmitida
from app.infrastructure.external_services.arca_client import AfipSdkInvoiceIssuer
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
