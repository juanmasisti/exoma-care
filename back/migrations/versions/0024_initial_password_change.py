"""Require new patient accounts to change their initial password."""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("users") as batch_op:
            batch_op.alter_column(
                "username",
                existing_type=sa.String(length=100),
                type_=sa.String(length=255),
                existing_nullable=False,
            )
    else:
        op.alter_column(
            "users",
            "username",
            existing_type=sa.String(length=100),
            type_=sa.String(length=255),
            existing_nullable=False,
        )


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM users WHERE length(username) > 100 LIMIT 1")).first():
        raise RuntimeError("No se puede acortar users.username: hay valores de más de 100 caracteres.")
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("users") as batch_op:
            batch_op.alter_column(
                "username",
                existing_type=sa.String(length=255),
                type_=sa.String(length=100),
                existing_nullable=False,
            )
    else:
        op.alter_column(
            "users",
            "username",
            existing_type=sa.String(length=255),
            type_=sa.String(length=100),
            existing_nullable=False,
        )
    op.drop_column("users", "must_change_password")