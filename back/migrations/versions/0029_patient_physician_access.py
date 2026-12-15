"""Médicos a los que el paciente les dio acceso a su historia clínica, además del médico que lo creó."""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "patient_physician_access",
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("physician_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_patient_physician_access_physician_id", "patient_physician_access", ["physician_id"])


def downgrade():
    op.drop_index("ix_patient_physician_access_physician_id", table_name="patient_physician_access")
    op.drop_table("patient_physician_access")
