from datetime import datetime, timedelta, UTC
import pytest
from sqlalchemy.exc import IntegrityError
from test_study_request_repository import engine, session, repo, new_study
from app.infrastructure.database.payment_models import PaymentQuoteModel, PaymentAttemptModel


def quote(repo, session):
    study = new_study(repo)
    budget = repo.create_budget(study_id=study.id, gene_count=1, base_cents=50000, extra_genes=0,
        extra_cents=0, total_cents=50000, currency='USD', issued_by_user_id=20)
    q = PaymentQuoteModel(study_id=study.id, budget_id=budget.id, patient_id=1, method='efectivo',
        total_usd_cents=50000, coverage_percent='0', net_usd_cents=50000, discount_usd_cents=0,
        rate='1000', ars_cents=50000000, expires_at=datetime.now(UTC)+timedelta(minutes=30))
    session.add(q); session.commit()
    return q


def test_database_allows_only_one_active_attempt_per_budget(session, repo):
    q = quote(repo, session)
    a = PaymentAttemptModel(quote_id=q.id, study_id=q.study_id, active_budget_id=q.budget_id,
        created_by=40, request_key='first', method='efectivo', status='pendiente')
    session.add(a); session.commit()
    session.add(PaymentAttemptModel(quote_id=q.id, study_id=q.study_id, active_budget_id=q.budget_id,
        created_by=40, request_key='second', method='efectivo', status='pendiente'))
    with pytest.raises(IntegrityError): session.commit()
    session.rollback()
    assert session.get(PaymentAttemptModel,a.id).status == 'pendiente'
