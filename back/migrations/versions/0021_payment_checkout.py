"""Persistencia de pagos y cotizaciones sin alterar operaciones históricas."""
from alembic import op
import sqlalchemy as sa
revision = "0021"
down_revision = "0020"
branch_labels = depends_on = None

def upgrade():
    op.create_table('payment_quotes',
        sa.Column('id', sa.String(length=36), nullable=False, primary_key=True),
        sa.Column('study_id', sa.Integer(), sa.ForeignKey('studies.id'), nullable=False),
        sa.Column('budget_id', sa.Integer(), sa.ForeignKey('study_budgets.id'), nullable=False),
        sa.Column('patient_id', sa.Integer(), sa.ForeignKey('patients.id'), nullable=False),
        sa.Column('method', sa.String(length=20), nullable=False),
        sa.Column('total_usd_cents', sa.BigInteger(), nullable=False),
        sa.Column('coverage_percent', sa.String(length=32), nullable=False),
        sa.Column('net_usd_cents', sa.BigInteger(), nullable=False),
        sa.Column('discount_usd_cents', sa.BigInteger(), nullable=False),
        sa.Column('coupon_code', sa.String(length=64), nullable=True),
        sa.Column('rate', sa.String(length=32), nullable=False),
        sa.Column('ars_cents', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_payment_quotes_study_id', 'payment_quotes', ['study_id'])
    op.create_table('payment_attempts',
        sa.Column('id', sa.String(length=36), nullable=False, primary_key=True),
        sa.Column('quote_id', sa.String(length=36), sa.ForeignKey('payment_quotes.id'), nullable=False),
        sa.Column('study_id', sa.Integer(), sa.ForeignKey('studies.id'), nullable=False),
        sa.Column('active_budget_id', sa.Integer(), sa.ForeignKey('study_budgets.id'), nullable=True),
        sa.Column('active_coupon_code', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('request_key', sa.String(length=100), nullable=False),
        sa.Column('method', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('preference_id', sa.String(length=120), nullable=True),
        sa.Column('checkout_url', sa.String(length=1000), nullable=True),
        sa.Column('preference_closed', sa.Boolean(), nullable=False),
        sa.Column('operation_id', sa.Integer(), sa.ForeignKey('financial_operations.id'), nullable=True),
        sa.Column('confirmed_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('coupon_state', sa.String(length=30), nullable=False),
        sa.Column('issues', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('quote_id', name=None),
        sa.UniqueConstraint('operation_id', name=None),
        sa.UniqueConstraint('active_coupon_code', name=None),
        sa.UniqueConstraint('active_budget_id', name=None),
        sa.UniqueConstraint('preference_id', name=None),
        sa.UniqueConstraint('created_by', 'request_key', name='uq_payment_request_key'),
    )
    op.create_index('ix_payment_attempts_study_id', 'payment_attempts', ['study_id'])
    op.create_table('provider_payments',
        sa.Column('id', sa.String(length=120), nullable=False, primary_key=True),
        sa.Column('attempt_id', sa.String(length=36), sa.ForeignKey('payment_attempts.id'), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('status_detail', sa.String(length=120), nullable=True),
        sa.Column('amount_cents', sa.BigInteger(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('installments', sa.Integer(), nullable=True),
        sa.Column('method', sa.String(length=60), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_provider_payments_attempt_id', 'provider_payments', ['attempt_id'])
    op.create_table('payment_events',
        sa.Column('id', sa.String(length=64), nullable=False, primary_key=True),
        sa.Column('payment_id', sa.String(length=120), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )

def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM payment_attempts')).scalar():
        raise RuntimeError("No se puede quitar la migración con intentos de pago registrados.")
    op.drop_table('payment_events')
    op.drop_table('provider_payments')
    op.drop_table('payment_attempts')
    op.drop_table('payment_quotes')
