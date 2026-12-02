"""Factura electrónica de ARCA (wsfe) con Afip SDK, en modo desarrollo.

Implementa la interfaz InvoiceIssuer del dominio. afip.py es sincrónica, pero settle() es async:
la llamada corre en otro hilo con asyncio.to_thread para no frenar el servidor.
Cualquier error de ARCA se traduce a ExternalServiceError, nunca con el token en el mensaje.
"""
import asyncio
from datetime import UTC, datetime
import httpx
from afip import Afip
from app.domain.entities.invoice import DatosFactura, FacturaEmitida
from app.domain.entities.logistics import TIMEZONE, study_code
from app.infrastructure.external_services.errors import ExternalServiceError

FACTURA_C = 11
SERVICIOS = 2
DNI = 96
CONSUMIDOR_FINAL = 5


def yyyymmdd(value) -> int:
    """Convierte un date o datetime al entero AAAAMMDD que pide ARCA."""
    return int(value.strftime("%Y%m%d"))


def ddmmyyyy(value) -> str:
    """Fecha DD/MM/YYYY en hora argentina. SQLite devuelve datetimes sin zona: son UTC."""
    if isinstance(value, datetime):
        value = (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(TIMEZONE)
    return value.strftime("%d/%m/%Y")


def datos_plantilla(invoice, patient, method, settings) -> dict:
    """Body de POST /api/v1/pdfs con la plantilla invoice-c. Mismos datos que se mandaron a ARCA."""
    importe = invoice.amount_ars_cents / 100
    emision = ddmmyyyy(invoice.issued_at)
    servicio = ddmmyyyy(invoice.created_at)  # el día del pago, como FchServDesde
    return {
        "file_name": f"factura-{invoice.numero}.pdf",
        "template": {"name": "invoice-c", "params": {
            "voucher_number": invoice.numero,
            "sales_point": invoice.punto_venta,
            "issue_date": emision,
            "cae_due_date": ddmmyyyy(invoice.vencimiento_cae),
            "issuer_cuit": settings.afip_cuit,
            "cae": int(invoice.cae),
            "issuer_business_name": settings.invoice_issuer_name,
            "issuer_address": settings.invoice_issuer_address,
            "issuer_iva_condition": settings.invoice_issuer_iva_condition,
            "issuer_gross_income": settings.invoice_issuer_gross_income,
            "issuer_activity_start_date": settings.invoice_issuer_activity_start,
            "receiver_name": f"{patient['first_name']} {patient['last_name']}",
            "receiver_address": "-",
            "receiver_document_type": DNI,
            "receiver_document_number": int(patient["dni"]),
            "receiver_iva_condition": "Consumidor Final",
            "sale_condition": "Contado" if method == "efectivo" else "Otra",
            "currency_id": "ARS",
            "currency_rate": 1,
            "concept": SERVICIOS,
            "items": [{"description": f"Estudio de exoma {study_code(invoice.study_id)}",
                       "quantity": 1, "unit_price": importe, "subtotal": importe}],
            "vat_amount": 0,
            "tributes_amount": 0,
            "total_amount": importe,
            "billing_from": servicio,
            "billing_to": servicio,
            "payment_due_date": emision,  # como FchVtoPago
            "net_amount_taxed": importe,
            "net_amount_untaxed": 0,
            "exempt_amount": 0,
            "invoice_footer_note": "Comprobante de prueba – sin validez fiscal",
        }},
    }


class AfipSdkInvoiceIssuer:
    def __init__(self, cuit: int, access_token: str, punto_venta: int = 1, afip=None):
        self.punto_venta = punto_venta
        # "afip" se puede inyectar: en las pruebas se pasa un doble y no se sale a internet
        self.afip = afip or Afip({"CUIT": cuit, "access_token": access_token})

    async def emitir(self, datos: DatosFactura) -> FacturaEmitida:
        return await asyncio.to_thread(self._emitir, datos)

    async def pdf(self, data: dict) -> bytes:
        """Pide el PDF a Afip SDK y baja el archivo del link que devuelve (vence a las 24 h)."""
        try:
            # afip.py no pone timeout: sin wait_for, un Afip SDK colgado colgaría la descarga.
            res = await asyncio.wait_for(asyncio.to_thread(self.afip.ElectronicBilling.createPDF, data), 20)
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                archivo = await client.get(res["file"])
                archivo.raise_for_status()
            if not archivo.content.startswith(b"%PDF"):
                raise ValueError("El link no devolvió un PDF.")
        except Exception as exc:  # noqa: BLE001 — afip.py lanza Exception genérica
            raise ExternalServiceError("Afip SDK", "No se pudo generar el PDF de la factura.", 502) from exc
        return archivo.content

    def _emitir(self, datos: DatosFactura) -> FacturaEmitida:
        importe = datos.importe_ars_cents / 100
        servicio = yyyymmdd(datos.fecha_servicio)
        emision = yyyymmdd(datos.fecha_emision)
        data = {
            "CantReg": 1,
            "PtoVta": self.punto_venta,
            "CbteTipo": FACTURA_C,
            "Concepto": SERVICIOS,
            "DocTipo": DNI,
            "DocNro": int(datos.dni),
            "CbteFch": emision,
            "FchServDesde": servicio,  # obligatorias cuando el concepto es servicios
            "FchServHasta": servicio,
            "FchVtoPago": emision,  # ARCA no acepta un vencimiento anterior a CbteFch
            "ImpTotal": importe,
            "ImpTotConc": 0,
            "ImpNeto": importe,  # en Factura C, neto = total
            "ImpOpEx": 0,
            "ImpIVA": 0,  # Factura C no discrimina IVA
            "ImpTrib": 0,
            "MonId": "PES",
            "MonCotiz": 1,
            "CondicionIVAReceptorId": CONSUMIDOR_FINAL,  # obligatorio desde el 1/12/2026
        }
        try:
            res = self.afip.ElectronicBilling.createNextVoucher(data)
        except Exception as exc:  # noqa: BLE001 — afip.py no tiene errores propios estables
            raise ExternalServiceError("ARCA", "ARCA no autorizó la factura.", 502) from exc
        try:
            return FacturaEmitida(
                tipo=FACTURA_C,
                punto_venta=self.punto_venta,
                numero=int(res["voucherNumber"]),
                cae=str(res["CAE"]),
                vencimiento_cae=datetime.strptime(str(res["CAEFchVto"]), "%Y-%m-%d").date(),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ExternalServiceError("ARCA", "ARCA devolvió una respuesta inesperada.", 502) from exc
