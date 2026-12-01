"""Cotizaciones y cobros: el retorno del checkout nunca confirma un pago."""
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy.exc import IntegrityError
from app.api.catalog_dependencies import get_current_user
from app.api.payment_dependencies import get_payment_checkout
from app.domain.entities.payment import PaymentConflict
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.payment_reconciliation import reconcile

router=APIRouter(prefix='/api/solicitudes-estudio/{study_id}/pagos',tags=['pagos'],responses={401:{'description':'Sin sesión'},403:{'description':'Sin permiso'},404:{'description':'Estudio o intento inexistente'},409:{'description':'Estado incompatible o intento activo'},422:{'description':'Datos inválidos'},503:{'description':'Proveedor o configuración no disponible'}})

class QuoteRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    method: Literal['efectivo','mercadopago']
    coupon_code: str | None = Field(default=None,max_length=64)

class StartRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    quote_id: str = Field(min_length=36,max_length=36)

class CashRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    received_cents: int = Field(ge=0,strict=True)

async def execute(service, action):
    try: return await action()
    except Exception as exc:
        service.repo.rollback()
        if isinstance(exc,HTTPException): raise
        if isinstance(exc,(PaymentConflict,IntegrityError)): code,message=409,str(exc) if isinstance(exc,PaymentConflict) else 'La operación ya está en curso.'
        elif isinstance(exc,PermissionError): code,message=403,str(exc)
        elif isinstance(exc,LookupError): code,message=404,str(exc)
        elif isinstance(exc,ExternalServiceError): code,message=503,'No se pudo verificar la operación con el proveedor. Actualizá el estado antes de reintentar.'
        elif isinstance(exc,ValueError): code,message=422,str(exc)
        else: raise
        raise HTTPException(code,detail=message) from None

@router.post('/cotizaciones',status_code=201)
async def quote(study_id:PositiveInt,body:QuoteRequest,actor=Depends(get_current_user),service=Depends(get_payment_checkout)):
    return await execute(service,lambda:service.quote(study_id,actor,body.method,body.coupon_code))

@router.post('/mercadopago')
async def start_mp(study_id:PositiveInt,body:StartRequest,actor=Depends(get_current_user),service=Depends(get_payment_checkout),idempotency_key:str=Header(min_length=1,max_length=100)):
    return await execute(service,lambda:service.start(study_id,actor,body.quote_id,'mercadopago',idempotency_key))

@router.post('/efectivo')
async def start_cash(study_id:PositiveInt,body:StartRequest,actor=Depends(get_current_user),service=Depends(get_payment_checkout),idempotency_key:str=Header(min_length=1,max_length=100)):
    return await execute(service,lambda:service.start(study_id,actor,body.quote_id,'efectivo',idempotency_key))

@router.get('')
async def list_payments(study_id:PositiveInt,actor=Depends(get_current_user),service=Depends(get_payment_checkout)):
    async def action(): return service.list(study_id,actor)
    return await execute(service,action)

@router.post('/{attempt_id}/confirmar-efectivo')
async def confirm_cash(study_id:PositiveInt,attempt_id:str,body:CashRequest,actor=Depends(get_current_user),service=Depends(get_payment_checkout)):
    return await execute(service,lambda:service.confirm_cash(study_id,actor,attempt_id,body.received_cents))

@router.post('/{attempt_id}/conciliar')
async def refresh(study_id:PositiveInt,attempt_id:str,actor=Depends(get_current_user),service=Depends(get_payment_checkout)):
    async def action():
        service.get_attempt(study_id,actor,attempt_id)
        return await reconcile(service,attempt_id)
    return await execute(service,action)

@router.post('/{attempt_id}/cerrar')
async def close(study_id:PositiveInt,attempt_id:str,actor=Depends(get_current_user),service=Depends(get_payment_checkout)):
    return await execute(service,lambda:service.close(study_id,actor,attempt_id))
