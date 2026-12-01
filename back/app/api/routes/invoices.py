"""Factura electrónica del estudio: la ven el paciente dueño y administración."""
import logging
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import PositiveInt
from app.api.catalog_dependencies import get_current_user
from app.api.invoice_dependencies import get_invoice_patients, get_invoice_repository
from app.api.payment_dependencies import get_payment_checkout
from app.api.routes.payments import execute
from app.config import get_settings
from app.domain.entities.payment import PaymentConflict
from app.infrastructure.external_services.arca_client import datos_plantilla
from app.infrastructure.invoice_pdf import invoice_pdf
from app.use_cases.payment_checkout import ADMIN_ROLES

logger = logging.getLogger(__name__)

router = APIRouter(prefix='/api/solicitudes-estudio/{study_id}/factura', tags=['facturas'],
                   responses={401: {'description': 'Sin sesión'}, 403: {'description': 'Sin permiso'},
                              404: {'description': 'Estudio o factura inexistente'},
                              409: {'description': 'Factura en un estado incompatible'},
                              503: {'description': 'Facturación no configurada'}})


def view(invoice):
    return {'status': invoice.status, 'tipo': invoice.tipo, 'punto_venta': invoice.punto_venta,
            'numero': invoice.numero, 'cae': invoice.cae, 'vencimiento_cae': invoice.vencimiento_cae,
            'amount_ars_cents': invoice.amount_ars_cents, 'error': invoice.error, 'issued_at': invoice.issued_at}


def find(service, invoices, study_id, actor):
    # access() deja pasar al paciente dueño y a administración; al resto le da 403 y al estudio inexistente, 404.
    service.access(study_id, actor)
    invoice = invoices.for_study(study_id)
    if invoice is None:
        raise LookupError('El estudio todavía no tiene factura.')
    return invoice


@router.get('')
async def get_invoice(study_id: PositiveInt, actor=Depends(get_current_user), service=Depends(get_payment_checkout),
                      invoices=Depends(get_invoice_repository)):
    async def action(): return view(find(service, invoices, study_id, actor))
    return await execute(service, action)


@router.get('/pdf', response_class=Response, responses={200: {'content': {'application/pdf': {}}}})
async def get_invoice_pdf(study_id: PositiveInt, actor=Depends(get_current_user), service=Depends(get_payment_checkout),
                          invoices=Depends(get_invoice_repository), patients=Depends(get_invoice_patients)):
    async def action():
        invoice = find(service, invoices, study_id, actor)
        if invoice.status != 'emitida':
            raise PaymentConflict('La factura todavía no fue emitida.')
        patient = patients.get(invoice.patient_id, None)
        pdf = await afip_pdf(service, invoices, invoice, patient) or invoice_pdf(invoice, patient['dni'])
        return Response(pdf, media_type='application/pdf',
                        headers={'Content-Disposition': f'attachment; filename="factura-{invoice.numero}.pdf"'})
    return await execute(service, action)


async def afip_pdf(service, invoices, invoice, patient):
    """PDF con la plantilla de Afip SDK; None si no está configurada o falla, y se usa el simple."""
    if service.invoices is None:
        return None
    try:
        data = datos_plantilla(invoice, patient, invoices.payment_method(invoice.operation_id), get_settings())
        return await service.invoices.issuer.pdf(data)
    except Exception as exc:  # noqa: BLE001 — cualquier falla cae al PDF simple, nunca rompe la descarga
        logger.warning("PDF de Afip SDK no disponible para la factura %s: %s", invoice.id, exc)
        return None


@router.post('/reintentar')
async def retry_invoice(study_id: PositiveInt, actor=Depends(get_current_user), service=Depends(get_payment_checkout),
                        invoices=Depends(get_invoice_repository)):
    async def action():
        if actor.role not in ADMIN_ROLES:
            raise PermissionError('Solo administración puede reintentar la factura.')
        invoice = find(service, invoices, study_id, actor)
        if service.invoices is None:
            raise HTTPException(503, detail='La facturación no está configurada.')
        return view(await service.invoices.reintentar(invoice))
    return await execute(service, action)
