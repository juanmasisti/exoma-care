import asyncio
from types import SimpleNamespace
from decimal import Decimal
import pytest
from test_payment_checkout import checkout, run
from test_study_request_repository import engine,session,repo,PATIENT,ADMIN
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.payment_reconciliation import reconcile
from app.domain.entities.payment import PaymentConflict

class Gateway:
    def __init__(self): self.items=[]; self.created=0; self.closed=0; self.reference=None
    async def create_preference(self,reference,study_id,ars_cents):
        self.created+=1; self.reference=reference
        return {'id':'p-'+reference,'checkout_url':'https://sandbox.mercadopago.com.ar/checkout'}
    async def is_test_collector(self,collector_id): return False
    async def find_payments(self,reference): return self.items
    async def get_payment(self,id): return next(p for p in self.items if p['id']==id)
    async def close_preference(self,id): self.closed+=1
    async def find_preference(self,reference): return None


def start_mp(checkout):
    service,id=checkout
    service.gateway=Gateway(); service.settings.mp_collector_id='123'; service.settings.mp_environment='test'
    q=run(service.quote(id,PATIENT,'mercadopago'))
    a=run(service.start(id,PATIENT,q['id'],'mercadopago','mp'))
    return service,id,a


def payment(a,**changes):
    return dict(id='111',external_reference=a['id'],collector_id=123,live_mode=False,
        transaction_amount=500000,currency_id='ARS',status='approved',installments=3,payment_method_id='visa',**changes)


def test_approved_is_idempotent_and_rejected_does_not_close_checkout(checkout,repo):
    service,id,a=start_mp(checkout)
    p=payment(a); p['status']='rejected'; service.gateway.items=[p]
    run(reconcile(service,a['id']))
    assert repo.get_study(id).status=='pendiente_pago'
    assert service.repo.attempt(a['id']).active_budget_id is not None
    p['status']='approved'
    run(reconcile(service,a['id'])); run(reconcile(service,a['id']))
    assert repo.get_study(id).status=='pagado'
    assert len(repo.list_operations(id))==1
    assert service.repo.payments(a['id'])[0].installments==3
    assert service.gateway.closed==1


@pytest.mark.parametrize('field,value',[('collector_id',999),('live_mode',True),('currency_id','USD'),('transaction_amount',1)])
def test_mismatch_never_enables_study(checkout,repo,field,value):
    service,id,a=start_mp(checkout)
    p=payment(a); p[field]=value; service.gateway.items=[p]
    result=run(reconcile(service,a['id']))
    assert result['status']=='requiere_revision' and not repo.list_operations(id)
    assert repo.get_study(id).status=='pendiente_pago'


def test_second_approved_payment_is_recorded_as_incident(checkout,repo):
    service,id,a=start_mp(checkout)
    p=payment(a); service.gateway.items=[p]; run(reconcile(service,a['id']))
    service.gateway.items.append({**p,'id':'222'})
    result=run(reconcile(service,a['id']))
    assert 'cobro_duplicado' in result['issues'] and len(result['payments'])==2
    assert len(repo.list_operations(id))==1


def test_unknown_creation_is_not_repeated(checkout):
    service,id=checkout
    class Unknown(Gateway):
        async def create_preference(self,*args):
            self.created+=1; raise ExternalServiceError('MP','Timeout',503)
    service.gateway=Unknown()
    q=run(service.quote(id,PATIENT,'mercadopago'))
    first=run(service.start(id,PATIENT,q['id'],'mercadopago','same'))
    second=run(service.start(id,PATIENT,q['id'],'mercadopago','same'))
    assert first['id']==second['id'] and first['status']=='requiere_revision'
    assert service.gateway.created==1


def test_coupon_failure_after_approved_keeps_payment_and_blocks_reuse(checkout,repo):
    service,id=checkout
    repo.add_coupons([('coupon',20)]); repo.assign_coupon_to_medico('coupon',10); repo.assign_coupon_to_patient('coupon',10,1); repo.commit()
    class Coupons:
        calls=0
        async def listar(self,**kw): return {'items':[{'codigo':'coupon','estado':'paciente','paciente_id':'40','porcentaje_descuento':20}],'total':1}
        async def canjear(self,*args):
            self.calls+=1; raise ExternalServiceError('Cupones','Timeout',503)
    service.coupons=Coupons(); service.gateway=Gateway(); service.settings.mp_collector_id='123'; service.settings.mp_environment='test'
    q=run(service.quote(id,PATIENT,'mercadopago','coupon'))
    a=run(service.start(id,PATIENT,q['id'],'mercadopago','coupon'))
    p=payment(a); p['transaction_amount']=400000; service.gateway.items=[p]
    result=run(reconcile(service,a['id'])); run(reconcile(service,a['id']))
    assert repo.get_study(id).status=='pagado'
    assert 'cupon_pendiente_conciliacion' in result['issues']
    assert service.coupons.calls==1
    assert repo.get_coupon('coupon').status=='canjeando'


def test_zero_coupon_requires_confirmation(checkout,repo):
    service,id=checkout
    repo.add_coupons([('free',100)]); repo.assign_coupon_to_medico('free',10); repo.assign_coupon_to_patient('free',10,1); repo.commit()
    class Coupons:
        async def listar(self,**kw): return {'items':[{'codigo':'free','estado':'paciente','paciente_id':'40','porcentaje_descuento':100}],'total':1}
        async def canjear(self,*args): raise ExternalServiceError('Cupones','Timeout',503)
    service.coupons=Coupons()
    q=run(service.quote(id,PATIENT,'mercadopago','free'))
    a=run(service.start(id,PATIENT,q['id'],'mercadopago','free'))
    assert repo.get_study(id).status=='pendiente_pago' and not repo.list_operations(id)


def test_cash_refresh_never_redeems_before_collection(checkout,repo):
    service,id=checkout
    repo.add_coupons([('cash',20)]); repo.assign_coupon_to_medico('cash',10); repo.assign_coupon_to_patient('cash',10,1); repo.commit()
    class Coupons:
        calls=0
        async def listar(self,**kw): return {'items':[{'codigo':'cash','estado':'paciente','paciente_id':'40','porcentaje_descuento':20}],'total':1}
        async def canjear(self,*args): self.calls+=1
    service.coupons=Coupons()
    q=run(service.quote(id,PATIENT,'efectivo','cash'))
    a=run(service.start(id,PATIENT,q['id'],'efectivo','cash'))
    run(reconcile(service,a['id']))
    assert service.coupons.calls==0
    assert not repo.list_operations(id)


def test_unknown_checkout_is_recovered_without_another_post(checkout):
    service,id=checkout
    class Unknown(Gateway):
        async def create_preference(self,*args):
            self.created+=1; raise ExternalServiceError('MP','Timeout',503)
        async def find_preference(self,reference):
            return {'id':'recovered','checkout_url':'https://sandbox.mercadopago.com.ar/checkout'}
    service.gateway=Unknown()
    q=run(service.quote(id,PATIENT,'mercadopago'))
    a=run(service.start(id,PATIENT,q['id'],'mercadopago','recover'))
    result=run(reconcile(service,a['id']))
    assert result['checkout_url'] and result['status']=='pendiente'
    assert service.gateway.created==1


def test_zero_coupon_recovers_by_read_without_redeeming_twice(checkout,repo):
    service,id=checkout
    repo.add_coupons([('free',100)]); repo.assign_coupon_to_medico('free',10); repo.assign_coupon_to_patient('free',10,1); repo.commit()
    class Coupons:
        used=False
        calls=0
        async def listar(self,**kw): return {'items':[{'codigo':'free','estado':'usado' if self.used else 'paciente','paciente_id':'40','porcentaje_descuento':100}],'total':1}
        async def canjear(self,*args):
            self.calls+=1; self.used=True
            raise ExternalServiceError('Cupones','Timeout after write',503)
    service.coupons=Coupons()
    q=run(service.quote(id,PATIENT,'mercadopago','free'))
    a=run(service.start(id,PATIENT,q['id'],'mercadopago','free'))
    assert not repo.list_operations(id)
    result=run(reconcile(service,a['id']))
    assert result['status']=='confirmado' and service.coupons.calls==1
    assert repo.get_coupon('free').status=='usado'


def test_refund_and_stale_approval_do_not_create_another_charge(checkout,repo):
    service,id,a=start_mp(checkout)
    p=payment(a); service.gateway.items=[p]; run(reconcile(service,a['id']))
    p['status']='refunded'; run(reconcile(service,a['id']))
    p['status']='approved'; result=run(reconcile(service,a['id']))
    assert result['payments'][0]['status']=='refunded'
    assert 'reembolso_o_contracargo' in result['issues'] and len(repo.list_operations(id))==1


def test_checkout_close_cannot_overwrite_concurrent_confirmation(checkout,repo):
    from app.use_cases.payment_reconciliation import apply_payment
    service,id,a=start_mp(checkout)
    async def closing(preference_id):
        await apply_payment(service,payment(a))
    service.gateway.close_preference=closing
    result=run(service.close(id,PATIENT,a['id']))
    assert result['status']=='confirmado'
    assert repo.get_study(id).status=='pagado'
    assert 'cierre_mp_pendiente_verificacion' not in result['issues']


def test_refund_between_evidence_and_settlement_never_enables_study(checkout,repo,monkeypatch):
    import app.use_cases.payment_reconciliation as module
    service,id,a=start_mp(checkout)
    original=module.settle
    async def refund_before_settle(service,attempt_id,actor_id=None):
        refunded=payment(a); refunded['status']='refunded'
        await module.apply_payment(service,refunded)
        await original(service,attempt_id,actor_id)
    monkeypatch.setattr(module,'settle',refund_before_settle)
    run(module.apply_payment(service,payment(a)))
    assert not repo.list_operations(id)
    assert repo.get_study(id).status=='pendiente_pago'
    assert service.repo.attempt(a['id']).status=='requiere_revision'


def test_verified_test_seller_recovers_live_mode_payment(checkout,repo):
    service,id,a=start_mp(checkout)
    p=payment(a); p['live_mode']=True; service.gateway.items=[p]
    run(reconcile(service,a['id']))
    assert repo.get_study(id).status=='pendiente_pago'
    async def verified(collector_id):
        assert str(collector_id)=='123'
        return True
    service.gateway.is_test_collector=verified
    result=run(reconcile(service,a['id']))
    assert result['status']=='confirmado'
    assert 'pago_no_coincide' not in result['issues']
    run(reconcile(service,a['id']))
    assert len(repo.list_operations(id))==1
