"""Store patient clinical details as they were when each study was requested."""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "studies",
        sa.Column("patient_snapshot", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("studies", "patient_snapshot")
