import hashlib
import hmac
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_payment_checkout import checkout, run
from test_payment_reconciliation import Gateway, payment
from test_study_request_repository import engine,session,repo,PATIENT,ADMIN,PHYSICIAN
from app.api.catalog_dependencies import get_current_user
from app.api.payment_dependencies import get_payment_checkout
from app.api.routes.payments import router
from app.api.routes.payment_webhooks import router as webhooks
from app.domain.entities.user import AuthenticatedUser
from app.domain.entities.roles import UserRole

@pytest.fixture
def client(checkout):
    service,id=checkout
    service.gateway=Gateway(); service.settings.mp_collector_id='123'
    service.settings.mp_webhook_secret=SecretStr('test-secret')
    app=FastAPI(); app.include_router(router); app.include_router(webhooks)
    def actor(request:Request):
        users={'patient':PATIENT,'admin':ADMIN,'physician':PHYSICIAN,
               'other':AuthenticatedUser(41,'other@test.test',UserRole.PATIENT),
               'manager':AuthenticatedUser(30,'manager@test.test',UserRole.MEDICAL_MANAGER)}
        if request.headers.get('user') not in users: raise HTTPException(401)
        return users[request.headers['user']]
    app.dependency_overrides[get_current_user]=actor
    app.dependency_overrides[get_payment_checkout]=lambda:service
    yield TestClient(app),service,f'/api/solicitudes-estudio/{id}/pagos'

def test_permissions_and_cash_contract(client,repo):
    c,s,url=client
    assert c.get(url).status_code==401
    for role in ('other','manager','physician'):
        assert c.get(url,headers={'user':role}).status_code==403
        assert c.post(url+'/cotizaciones',headers={'user':role},json={'method':'efectivo'}).status_code==403
    q=c.post(url+'/cotizaciones',headers={'user':'patient'},json={'method':'efectivo'}).json()
    assert c.post(url+'/efectivo',headers={'user':'patient'},json={'quote_id':q['id']}).status_code==422
    payload={'quote_id':q['id']}
    a=c.post(url+'/efectivo',headers={'user':'patient','Idempotency-Key':'cash'},json=payload).json()
    confirm=url+'/'+a['id']+'/confirmar-efectivo'
    for role in ('patient','other','physician','manager'):
        assert c.post(confirm,headers={'user':role},json={'received_cents':q['ars_cents']}).status_code==403
    assert c.post(confirm,headers={'user':'admin'},json={'received_cents':1}).status_code==422
    assert c.post(confirm,headers={'user':'admin'},json={'received_cents':q['ars_cents'],'method':'mp'}).status_code==422
    for _ in range(2):
        assert c.post(confirm,headers={'user':'admin'},json={'received_cents':q['ars_cents']}).json()['status']=='confirmado'
    assert len(repo.list_operations(1))==1

def test_webhook_signature_deduplication_and_out_of_order(client,repo):
    c,s,url=client
    q=run(s.quote(1,PATIENT,'mercadopago'))
    a=run(s.start(1,PATIENT,q['id'],'mercadopago','mp'))
    p=payment(a); s.gateway.items=[p]
    endpoint='/api/webhooks/mercadopago?data.id=111&type=payment'
    assert c.post(endpoint).status_code==401
    def headers(request_id):
        manifest=f'id:111;request-id:{request_id};ts:123;'
        digest=hmac.new(b'test-secret',manifest.encode(),hashlib.sha256).hexdigest()
        return {'x-request-id':request_id,'x-signature':f'ts=123,v1={digest}'}
    assert c.post(endpoint,headers=headers('first'),json={'status':'rejected'}).status_code==200
    assert c.post(endpoint,headers=headers('first')).status_code==200
    p['status']='pending'
    assert c.post(endpoint,headers=headers('older')).status_code==200
    assert len(repo.list_operations(1))==1
    assert s.repo.payments(a['id'])[0].status=='approved'

def test_client_cannot_supply_charge_amount_or_simulated_approval(client):
    c,s,url=client
    assert c.post(url+'/cotizaciones',headers={'user':'patient'},json={'method':'efectivo','ars_cents':1}).status_code==422
    assert c.post(url+'/mercadopago',headers={'user':'patient','Idempotency-Key':'x'},json={'quote_id':'x'*36,'status':'approved'}).status_code==422
