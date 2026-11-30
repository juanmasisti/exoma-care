import asyncio
from datetime import datetime, UTC, timedelta
from types import SimpleNamespace
import pytest
from test_study_request_repository import engine, session, repo, new_study, PATIENT, ADMIN, PHYSICIAN
from study_request_fakes import FakeInsurance, FakeCoupons
from app.use_cases.study_payments import StudyPaymentService
from app.infrastructure.repositories.sqlalchemy_payment_repository import SqlAlchemyPaymentRepository
from app.use_cases.payment_checkout import PaymentCheckout
from app.domain.entities.payment import PaymentConflict


def run(coro): return asyncio.run(coro)

@pytest.fixture
def checkout(session, repo):
    study = new_study(repo)
    repo.create_budget(study_id=study.id,gene_count=1,base_cents=50000,extra_genes=0,extra_cents=0,total_cents=50000,currency='USD',issued_by_user_id=20)
    repo.commit()
    run(StudyPaymentService(repo,FakeInsurance(),FakeCoupons()).elegir_modalidad(study.id,PATIENT,'particular'))
    settings = SimpleNamespace(payments_usd_ars_rate='1000', payments_quote_ttl_minutes=30)
    service = PaymentCheckout(SqlAlchemyPaymentRepository(session),repo,settings)
    return service, study.id


def test_cash_requires_patient_choice_and_staff_confirmation(checkout, repo):
    service, id = checkout
    q = run(service.quote(id,PATIENT,'efectivo'))
    assert q['ars_cents'] == 50000000 and q['net_usd_cents'] == 50000
    a = run(service.start(id,PATIENT,q['id'],'efectivo','one'))
    assert repo.get_study(id).status == 'pendiente_pago'
    assert run(service.start(id,PATIENT,q['id'],'efectivo','one'))['id'] == a['id']
    with pytest.raises(PermissionError): run(service.confirm_cash(id,PATIENT,a['id'],50000000))
    with pytest.raises(ValueError): run(service.confirm_cash(id,ADMIN,a['id'],50000))
    result = run(service.confirm_cash(id,ADMIN,a['id'],50000000))
    assert result['status'] == 'confirmado'
    assert repo.get_study(id).status == 'pagado'
    assert repo.list_operations(id)[0]['currency'] == 'USD'
    assert repo.list_operations(id)[0]['amount_cents'] == 50000
    run(service.confirm_cash(id,ADMIN,a['id'],50000000))
    assert len(repo.list_operations(id)) == 1


def test_quote_expires_and_rate_snapshot_is_respected(checkout):
    service,id = checkout
    q = run(service.quote(id,PATIENT,'efectivo'))
    service.settings.payments_usd_ars_rate='2000'
    a = run(service.start(id,PATIENT,q['id'],'efectivo','one'))
    assert a['quote']['ars_cents'] == 50000000
    with pytest.raises(PermissionError): run(service.quote(id,PHYSICIAN,'efectivo'))
    with pytest.raises(PaymentConflict): run(service.quote(id,PATIENT,'mercadopago'))
    run(service.close(id,PATIENT,a['id']))
    q2 = run(service.quote(id,PATIENT,'efectivo'))
    row=service.repo.quote(q2['id']); row.expires_at=datetime.now(UTC)-timedelta(seconds=1); service.repo.commit()
    with pytest.raises(PaymentConflict): run(service.start(id,PATIENT,q2['id'],'efectivo','two'))


def test_coverage_and_coupon_convert_only_patient_net(checkout,repo):
    service,id=checkout
    budget=repo.get_budget(id)
    repo.update_budget(budget.id,coverage_percent=50,patient_cents=25000,insurer_cents=25000,payment_mode='obra_social')
    repo.add_coupons([('half',20)]); repo.assign_coupon_to_medico('half',10); repo.assign_coupon_to_patient('half',10,1); repo.commit()
    class Coupons:
        async def listar(self,**kw): return {'items':[{'codigo':'half','estado':'paciente','paciente_id':'40','porcentaje_descuento':20}],'total':1}
        async def canjear(self,*args): return None
    service.coupons=Coupons()
    q=run(service.quote(id,PATIENT,'efectivo','half'))
    assert q['net_usd_cents']==20000 and q['ars_cents']==20000000
    a=run(service.start(id,PATIENT,q['id'],'efectivo','half'))
    run(service.confirm_cash(id,ADMIN,a['id'],q['ars_cents']))
    assert repo.get_study(id).status=='autorizado'


def test_reanalysis_cash_goes_directly_to_bioinformatics(checkout,repo,session):
    from app.infrastructure.database.study_models import StudyModel
    from app.domain.entities.study import StudyStatus
    service,id=checkout
    origin=new_study(repo)
    session.get(StudyModel,id).original_study_id=origin.id
    repo.commit()
    with pytest.raises(ValueError): run(service.quote(id,PATIENT,'efectivo','not-allowed'))
    q=run(service.quote(id,PATIENT,'efectivo'))
    a=run(service.start(id,PATIENT,q['id'],'efectivo','rean'))
    run(service.confirm_cash(id,ADMIN,a['id'],q['ars_cents']))
    assert repo.get_study(id).status==StudyStatus.IN_BIOINFORMATICS


def test_two_concurrent_attempts_cannot_claim_the_same_budget(checkout,engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from app.infrastructure.repositories.sqlalchemy_study_request_repository import SqlAlchemyStudyRequestRepository
    service,id=checkout
    quotes=[run(service.quote(id,PATIENT,'efectivo')) for _ in range(2)]
    service.repo.commit()
    barrier=Barrier(2)
    def start(index):
        with Session(engine,expire_on_commit=False) as session:
            other=PaymentCheckout(SqlAlchemyPaymentRepository(session),SqlAlchemyStudyRequestRepository(session),service.settings)
            barrier.wait(timeout=5)
            try: return run(other.start(id,PATIENT,quotes[index]['id'],'efectivo',str(index)))['id']
            except PaymentConflict: session.rollback(); return None
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(start,range(2)))
    assert len([item for item in results if item])==1
    assert len(service.repo.attempts(id))==1
