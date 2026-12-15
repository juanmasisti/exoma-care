import asyncio, hashlib, hmac, json
import httpx
import pytest
from app.infrastructure.external_services.mercadopago_client import MercadoPagoClient, verify_signature
from app.infrastructure.external_services.errors import ExternalServiceError


def test_preference_uses_server_amount_and_opaque_reference():
    sent=[]
    def handler(request):
        sent.append(request)
        return httpx.Response(201,json={'id':'pref-1','init_point':'https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=p'})
    client=MercadoPagoClient('secret','https://front.test','https://back.test',transport=httpx.MockTransport(handler))
    result=asyncio.run(client.create_preference('opaque',7,12345))
    body=json.loads(sent[0].content)
    assert body['items'][0]['unit_price']==123.45
    assert body['items'][0]['currency_id']=='ARS'
    assert body['external_reference']=='opaque'
    assert 'patient' not in sent[0].content.decode() and 'genes' not in sent[0].content.decode()
    assert 'mercadopago.com.ar' in result['checkout_url']


def test_preference_uses_init_point():
    data={'id':'pref-1','init_point':'https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=p',
          'sandbox_init_point':'https://sandbox.mercadopago.com.ar/checkout/v1/redirect?pref_id=p'}
    result=MercadoPagoClient.preference(data)
    assert result=={'id':'pref-1','checkout_url':'https://www.mercadopago.com.ar/checkout/v1/redirect?pref_id=p'}


def test_preference_rejects_foreign_host():
    with pytest.raises(ExternalServiceError):
        MercadoPagoClient.preference({'id':'pref-1','init_point':'https://evil.example/checkout?pref_id=p'})


def test_signature_requires_matching_id_and_request():
    signature=hmac.new(b'secret',b'id:123;request-id:req;ts:123456;',hashlib.sha256).hexdigest()
    assert verify_signature('secret',f'ts=123456,v1={signature}','req','123')
    assert not verify_signature('secret',f'ts=123456,v1={signature}','req','999')
    assert not verify_signature('secret','','req','123')


def test_timeout_is_not_retried():
    calls=[]
    def fail(request):
        calls.append(request); raise httpx.ReadTimeout('unknown')
    client=MercadoPagoClient('secret','https://front.test','https://back.test',transport=httpx.MockTransport(fail))
    with pytest.raises(ExternalServiceError): asyncio.run(client.create_preference('opaque',7,100))
    assert len(calls)==1


@pytest.mark.parametrize('user,expected', [
    ({'id':123,'tags':['test_user']},True),
    ({'id':999,'tags':['test_user']},False),
    ({'id':123,'tags':['normal']},False),
    ({'id':123},False),
])
def test_test_collector_requires_authenticated_identity_and_tag(user,expected):
    def handler(request):
        assert request.url.path=='/users/me'
        return httpx.Response(200,json=user)
    client=MercadoPagoClient('secret','https://front.test','https://back.test',transport=httpx.MockTransport(handler))
    assert asyncio.run(client.is_test_collector(123)) is expected
