"""Store patient clinical details as they were when each study was requested."""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("studies")}
    if "patient_snapshot" not in columns:
        op.add_column(
            "studies",
            sa.Column("patient_snapshot", sa.JSON(), nullable=True),
        )


def downgrade():
    # Keep stored clinical snapshots; dropping this column would irreversibly erase them.
    pass
