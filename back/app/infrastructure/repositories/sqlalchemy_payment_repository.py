from sqlalchemy import select, update
from app.infrastructure.database.payment_models import PaymentQuoteModel, PaymentAttemptModel, ProviderPaymentModel
from app.infrastructure.database.study_models import StudyModel


class SqlAlchemyPaymentRepository:
    def __init__(self, session): self.session = session
    def lock_study(self, study_id):
        # Real write lock, also on SQLite. Keep until commit/rollback; no network under lock.
        result = self.session.execute(update(StudyModel).where(StudyModel.id == study_id)
            .values(status=StudyModel.status).execution_options(synchronize_session=False))
        if not result.rowcount: raise LookupError('El estudio no existe.')
        self.session.expire_all()
    def quote(self, id): return self.session.get(PaymentQuoteModel, id, populate_existing=True)
    def attempt(self, id): return self.session.get(PaymentAttemptModel, id, populate_existing=True)
    def active(self, budget_id):
        return self.session.scalar(select(PaymentAttemptModel).where(PaymentAttemptModel.active_budget_id == budget_id))
    def by_key(self, actor_id, key):
        return self.session.scalar(select(PaymentAttemptModel).where(PaymentAttemptModel.created_by == actor_id, PaymentAttemptModel.request_key == key))
    def by_quote(self, quote_id):
        return self.session.scalar(select(PaymentAttemptModel).where(PaymentAttemptModel.quote_id == quote_id))
    def attempts(self, study_id):
        return list(self.session.scalars(select(PaymentAttemptModel).where(PaymentAttemptModel.study_id == study_id).order_by(PaymentAttemptModel.created_at.desc())))
    def payments(self, attempt_id):
        return list(self.session.scalars(select(ProviderPaymentModel).where(ProviderPaymentModel.attempt_id == attempt_id)))
    def add(self, entity): self.session.add(entity); self.session.flush()
    def commit(self): self.session.commit()
    def rollback(self): self.session.rollback()
