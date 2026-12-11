"""Recepción administrativa de datos de secuenciación: fecha UTC y usuario responsable.

Columnas nullable en `studies`: los estudios previos conservan null (no se inventan
recepciones históricas). Al recrear la tabla en SQLite se restaura el CHECK de estados.
"""
from alembic import op
import sqlalchemy as sa

revision = "0025"
down_revision = "0024"
branch_labels = depends_on = None

STUDY_STATUSES = (
    "creado",
    "pendiente_pago",
    "pendiente_autorizacion",
    "pagado",
    "autorizado",
    "rechazado",
    "turno_sacado",
    "listo_para_retirar",
    "requiere_remuestreo",
    "en_viaje_a_corea",
    "en_area_bioinformatica",
    "en_analisis",
    "resultado_disponible",
)
STATUS_CONSTRAINT = "ck_studies_status_valid"


def _restore_status_check():
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    table_sql = bind.scalar(
        sa.text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'studies'")
    )
    if table_sql and STATUS_CONSTRAINT not in table_sql:
        allowed = ", ".join(f"'{status}'" for status in STUDY_STATUSES)
        with op.batch_alter_table("studies") as batch_op:
            batch_op.create_check_constraint(STATUS_CONSTRAINT, f"status IN ({allowed})")


def upgrade():
    with op.batch_alter_table("studies") as batch_op:
        batch_op.add_column(sa.Column("data_received_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("data_received_by_user_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_studies_data_received_by_user_id_users",
            "users",
            ["data_received_by_user_id"],
            ["id"],
        )
    _restore_status_check()


def downgrade():
    with op.batch_alter_table("studies") as batch_op:
        batch_op.drop_constraint("fk_studies_data_received_by_user_id_users", type_="foreignkey")
        batch_op.drop_column("data_received_by_user_id")
        batch_op.drop_column("data_received_at")
    _restore_status_check()
