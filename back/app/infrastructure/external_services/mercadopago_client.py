"""Checkout Pro Preferences API. Escrituras sin reintentos automáticos."""
import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit, quote
import httpx
from app.infrastructure.external_services.errors import ExternalServiceError


def verify_signature(secret, signature, request_id, data_id):
    if not secret or not request_id or not re.fullmatch(r'[0-9]+',data_id or ''): return False
    try:
        parts=dict(piece.strip().split('=',1) for piece in signature.split(','))
        ts=parts['ts']; digest=parts['v1']
        if not ts.isdigit() or not re.fullmatch(r'[0-9a-f]{64}',digest): return False
        manifest=f'id:{data_id};request-id:{request_id};ts:{ts};'
        expected=hmac.new(secret.encode(),manifest.encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected,digest)
    except (KeyError,ValueError,AttributeError): return False


def public_url(value):
    parsed=urlsplit(value)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Configurá una URL pública HTTPS sin credenciales ni parámetros.')
    return value.rstrip('/')


class MercadoPagoClient:
    def __init__(self, token, frontend_url, backend_url, transport=None):
        if not token: raise ValueError('Falta configurar Mercado Pago.')
        self.token=token; self.front=public_url(frontend_url); self.back=public_url(backend_url)
        self.transport=transport

    async def _request(self,method,path,**kwargs):
        try:
            async with httpx.AsyncClient(base_url='https://api.mercadopago.com',timeout=10,transport=self.transport) as client:
                response=await client.request(method,path,headers={'Authorization':f'Bearer {self.token}'},**kwargs)
            if response.status_code>=400:
                raise ExternalServiceError('Mercado Pago','No se pudo completar la operación con Mercado Pago.',503)
            data=response.json()
            if not isinstance(data,dict): raise ValueError()
            return data
        except (httpx.RequestError,ValueError) as exc:
            raise ExternalServiceError('Mercado Pago','No se pudo verificar la respuesta de Mercado Pago.',503) from exc

    @staticmethod
    def preference(data):
        # Con cuentas de prueba, Checkout Pro se abre en init_point y ahí inicia sesión el comprador de prueba.
        url=data.get('init_point')
        parsed=urlsplit(url or '')
        if (not data.get('id') or parsed.scheme!='https' or parsed.hostname not in
            ('sandbox.mercadopago.com.ar','www.mercadopago.com.ar','mercadopago.com.ar') or parsed.username or parsed.password):
            raise ExternalServiceError('Mercado Pago','No se recibió un checkout de prueba válido.',502)
        return {'id':str(data['id']),'checkout_url':url}

    async def create_preference(self,reference,study_id,ars_cents):
        back_url=f'{self.front}/estudios/{study_id}?pago=retorno'
        data=await self._request('POST','/checkout/preferences',json={
            'external_reference':reference,
            'items':[{'id':reference,'title':'Servicio de laboratorio','quantity':1,'currency_id':'ARS',
                'unit_price':float(Decimal(ars_cents)/100)}],
            'back_urls':{'success':back_url,'failure':back_url,'pending':back_url},
            'auto_return':'approved','notification_url':f'{self.back}/api/webhooks/mercadopago',
            'payment_methods':{'excluded_payment_types':[{'id':'ticket'},{'id':'atm'}]},
            'expires':True,'expiration_date_from':datetime.now(UTC).isoformat(),
            'expiration_date_to':(datetime.now(UTC)+timedelta(days=1)).isoformat(),
        })
        return self.preference(data)

    async def find_preference(self,reference):
        result=await self._request('GET','/checkout/preferences/search',params={'external_reference':reference,'limit':2})
        elements=result.get('elements',[])
        if result.get('total',len(elements))!=1: return None
        data=await self._request('GET','/checkout/preferences/'+quote(str(elements[0]['id']),safe=''))
        if data.get('external_reference')!=reference: return None
        return self.preference(data)

    async def is_test_collector(self, collector_id):
        user = await self._request('GET', '/users/me')
        return (str(user.get('id')) == str(collector_id)
                and 'test_user' in (user.get('tags') or []))

    async def get_payment(self,payment_id):
        if not re.fullmatch(r'[0-9]+',str(payment_id)): raise ValueError('Identificador de pago inválido.')
        data=await self._request('GET',f'/v1/payments/{payment_id}')
        if str(data.get('id'))!=str(payment_id):
            raise ExternalServiceError('Mercado Pago','Identificador de pago inconsistente.',502)
        return data

    async def find_payments(self,reference):
        offset=0; payments=[]
        while True:
            data=await self._request('GET','/v1/payments/search',params={'external_reference':reference,'limit':100,'offset':offset})
            rows=data.get('results')
            if not isinstance(rows,list): raise ExternalServiceError('Mercado Pago','Listado de pagos inválido.',502)
            payments.extend(rows); offset+=len(rows)
            if offset>=data.get('paging',{}).get('total',offset): return payments
            if not rows or offset>1000: raise ExternalServiceError('Mercado Pago','La conciliación requiere revisión.',503)

    async def close_preference(self,preference_id):
        path='/checkout/preferences/'+quote(str(preference_id),safe='')
        end=datetime.now(UTC)-timedelta(seconds=1)
        await self._request('PUT',path,json={'expires':True,'expiration_date_from':(end-timedelta(days=1)).isoformat(),'expiration_date_to':end.isoformat()})
        data=await self._request('GET',path)
        try:
            expires=datetime.fromisoformat(data['expiration_date_to'].replace('Z','+00:00'))
            if data.get('expires') is not True or expires>datetime.now(UTC): raise ValueError()
        except (KeyError,ValueError,TypeError) as exc:
            raise ExternalServiceError('Mercado Pago','No se pudo verificar el cierre del checkout.',503) from exc
