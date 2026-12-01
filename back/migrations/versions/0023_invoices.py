"""Facturas electrónicas de ARCA: una por pago confirmado."""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("study_id", sa.Integer(), sa.ForeignKey("studies.id"), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("financial_operations.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount_ars_cents", sa.BigInteger(), nullable=False),
        sa.Column("tipo", sa.Integer(), nullable=True),
        sa.Column("punto_venta", sa.Integer(), nullable=True),
        sa.Column("numero", sa.Integer(), nullable=True),
        sa.Column("cae", sa.String(20), nullable=True),
        sa.Column("vencimiento_cae", sa.Date(), nullable=True),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("operation_id", name="uq_invoices_operation"),
    )
    op.create_index("ix_invoices_study_id", "invoices", ["study_id"])


def downgrade():
    op.drop_index("ix_invoices_study_id", table_name="invoices")
    op.drop_table("invoices")
