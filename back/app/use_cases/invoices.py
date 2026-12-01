"""Factura electrónica al confirmarse un pago. Best effort: nunca rompe el cobro."""
import logging
from datetime import UTC, datetime
from app.domain.entities.invoice import DatosFactura
from app.domain.entities.logistics import TIMEZONE
from app.domain.entities.payment import PaymentConflict
from app.use_cases.payment_checkout import utc
from app.infrastructure.database.invoice_models import InvoiceModel
from app.infrastructure.external_services.errors import ExternalServiceError

#El logger es un objeto que se utiliza para registrar mensajes de log en la aplicación.
logger = logging.getLogger(__name__)


class EmitirFactura:
    def __init__(self, invoices, issuer, patients):
        self.invoices, self.issuer, self.patients = invoices, issuer, patients

    async def por_pago(self, *, study_id, patient_id, operation_id, ars_cents, pagado_el):
        #si no hay monto, no se emite factura
        if not ars_cents:
            return None

        #en existente guardamos la factura para este pago (operation_id) si es que ya existe, sino None
        existente = self.invoices.for_operation(operation_id) 
        
        if existente and existente.status == "emitida":
            return existente
        paciente = self.patients.get(patient_id, None)
        dni = paciente["dni"]

        factura = existente or InvoiceModel(study_id=study_id, patient_id=patient_id,
                                            operation_id=operation_id, amount_ars_cents=ars_cents,
                                            status="pendiente")
        
        self.invoices.add(factura)
        self.invoices.commit()     # no mantener la transacción abierta durante la llamada a ARCA
        
        try:
            emitida = await self.issuer.emitir(DatosFactura(dni=dni, importe_ars_cents=ars_cents,
                                                            fecha_servicio=utc(pagado_el).astimezone(TIMEZONE).date(),
                                                            fecha_emision=datetime.now(TIMEZONE).date()))
        # ValueError: un DNI que no es número; el pago ya está guardado, la factura queda en error para reintentar.
        except (ExternalServiceError, ValueError) as exc:
            factura.status, factura.error = "error", str(exc)[:300]
            self.invoices.commit()
            logger.warning("No se pudo emitir la factura del estudio %s: %s", study_id, exc)
            return factura
        
        factura.tipo = emitida.tipo
        factura.punto_venta = emitida.punto_venta
        factura.numero = emitida.numero
        factura.cae = emitida.cae
        factura.vencimiento_cae = emitida.vencimiento_cae
        factura.status, factura.error, factura.issued_at = "emitida", None, datetime.now(UTC)
        self.invoices.commit()
        return factura

    async def reintentar(self, factura):
        if factura.status != "error" or not self.invoices.claim_retry(factura.id):
            raise PaymentConflict("Solo se reintenta una factura que quedó en error.")
        # La fecha del servicio es la del pago: la factura se creó en el mismo momento.
        return await self.por_pago(study_id=factura.study_id, patient_id=factura.patient_id,
                                   operation_id=factura.operation_id, ars_cents=factura.amount_ars_cents,
                                   pagado_el=factura.created_at)