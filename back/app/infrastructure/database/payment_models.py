"""Cotizaciones inmutables, intentos y evidencia mínima de pagos."""
from datetime import UTC, datetime
from uuid import uuid4
from sqlalchemy import String, Integer, BigInteger, DateTime, ForeignKey, UniqueConstraint, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.infrastructure.database.session import Base


def now(): return datetime.now(UTC)
def uid(): return str(uuid4())


class PaymentQuoteModel(Base):
    __tablename__ = 'payment_quotes'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    study_id: Mapped[int] = mapped_column(ForeignKey('studies.id'), index=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey('study_budgets.id'))
    patient_id: Mapped[int] = mapped_column(ForeignKey('patients.id'))
    method: Mapped[str] = mapped_column(String(20))
    total_usd_cents: Mapped[int] = mapped_column(BigInteger)
    coverage_percent: Mapped[str] = mapped_column(String(32))
    net_usd_cents: Mapped[int] = mapped_column(BigInteger)
    discount_usd_cents: Mapped[int] = mapped_column(BigInteger)
    coupon_code: Mapped[str | None] = mapped_column(String(64))
    rate: Mapped[str] = mapped_column(String(32))
    ars_cents: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaymentAttemptModel(Base):
    __tablename__ = 'payment_attempts'
    __table_args__ = (UniqueConstraint('created_by', 'request_key', name='uq_payment_request_key'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    quote_id: Mapped[str] = mapped_column(ForeignKey('payment_quotes.id'), unique=True)
    study_id: Mapped[int] = mapped_column(ForeignKey('studies.id'), index=True)
    # Nullable UNIQUE works on SQLite and PostgreSQL: one live checkout per budget/coupon.
    active_budget_id: Mapped[int | None] = mapped_column(ForeignKey('study_budgets.id'), unique=True)
    active_coupon_code: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'))
    request_key: Mapped[str] = mapped_column(String(100))
    method: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    preference_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    checkout_url: Mapped[str | None] = mapped_column(String(1000))
    preference_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    operation_id: Mapped[int | None] = mapped_column(ForeignKey('financial_operations.id'), unique=True)
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    coupon_state: Mapped[str] = mapped_column(String(30), default='sin_cupon')
    issues: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderPaymentModel(Base):
    __tablename__ = 'provider_payments'
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    attempt_id: Mapped[str] = mapped_column(ForeignKey('payment_attempts.id'), index=True)
    status: Mapped[str] = mapped_column(String(40))
    status_detail: Mapped[str | None] = mapped_column(String(120))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    installments: Mapped[int | None] = mapped_column(Integer)
    method: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PaymentEventModel(Base):
    __tablename__ = 'payment_events'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payment_id: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(30), default='procesado')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
