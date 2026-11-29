import hashlib
from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.exc import IntegrityError
from app.api.payment_dependencies import get_payment_checkout
from app.infrastructure.database.payment_models import PaymentEventModel
from app.infrastructure.external_services.mercadopago_client import verify_signature
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.payment_reconciliation import reconcile

router=APIRouter(prefix='/api/webhooks',tags=['pagos'])

@router.post('/mercadopago')
async def payment_webhook(request:Request,service=Depends(get_payment_checkout)):
    id=request.query_params.get('data.id','')
    request_id=request.headers.get('x-request-id','')
    signature=request.headers.get('x-signature','')
    secret=service.settings.mp_webhook_secret
    if not secret or not verify_signature(secret.get_secret_value(),signature,request_id,id):
        raise HTTPException(401,detail='Notificación no válida.')
    if request.query_params.get('type','payment')!='payment': return {'received':True}
    event_id=hashlib.sha256(f'{request_id}:{signature}:{id}'.encode()).hexdigest()
    if service.repo.session.get(PaymentEventModel,event_id): return {'received':True}
    try:
        service.repo.commit()
        payment=await service.require_gateway().get_payment(id)
        reference=payment.get('external_reference')
        a=service.repo.attempt(reference) if isinstance(reference,str) else None
        if a: await reconcile(service,a.id,payment)
        service.repo.add(PaymentEventModel(id=event_id,payment_id=id,status='procesado' if a else 'ajeno'))
        service.repo.commit()
    except IntegrityError:
        service.repo.rollback()
        if not service.repo.session.get(PaymentEventModel,event_id): raise
    except ExternalServiceError:
        service.repo.rollback(); raise HTTPException(503,detail='La notificación debe reintentarse.') from None
    return {'received':True}
