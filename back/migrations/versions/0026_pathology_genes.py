"""Persist requested genes per pathology for bioinformatics analysis."""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "study_pathologies",
        sa.Column("genes", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("study_pathologies", "genes")
