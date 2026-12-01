"""Factura electrónica de ARCA (wsfe) con Afip SDK, en modo desarrollo.

Implementa la interfaz InvoiceIssuer del dominio. afip.py es sincrónica, pero settle() es async:
la llamada corre en otro hilo con asyncio.to_thread para no frenar el servidor.
Cualquier error de ARCA se traduce a ExternalServiceError, nunca con el token en el mensaje.
"""
import asyncio
from datetime import datetime
from afip import Afip
from app.domain.entities.invoice import DatosFactura, FacturaEmitida
from app.infrastructure.external_services.errors import ExternalServiceError

FACTURA_C = 11
SERVICIOS = 2
DNI = 96
CONSUMIDOR_FINAL = 5


def yyyymmdd(value) -> int:
    """Convierte un date o datetime al entero AAAAMMDD que pide ARCA."""
    return int(value.strftime("%Y%m%d"))


class AfipSdkInvoiceIssuer:
    def __init__(self, cuit: int, access_token: str, punto_venta: int = 1, afip=None):
        self.punto_venta = punto_venta
        # "afip" se puede inyectar: en las pruebas se pasa un doble y no se sale a internet
        self.afip = afip or Afip({"CUIT": cuit, "access_token": access_token})

    async def emitir(self, datos: DatosFactura) -> FacturaEmitida:
        return await asyncio.to_thread(self._emitir, datos)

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
