"""Ids sin reutilizar en usuarios, pacientes, estudios y muestras (AUTOINCREMENT en SQLite).

Sin AUTOINCREMENT, SQLite da a una fila nueva el id más alto + 1, así que borrar las últimas filas
hace que se repitan ids. Esos ids van en claves de idempotencia de avisos (`resultado-{id}-aviso`,
`estudio-{id}-habilitado-...`, `remuestreo-...`) y en el código EST-xxxxxx: el servicio de avisos
rechazaba con 409 la clave repetida con otro contenido. Con AUTOINCREMENT SQLite guarda el id más
alto usado en `sqlite_sequence` y no lo vuelve a dar, como hace una secuencia en Postgres.

Cada tabla se reconstruye desde su propio SQL (procedimiento de SQLite para cambiar una tabla), así
se conservan CHECK, defaults, claves foráneas, índices y datos. Las migraciones corren con las
claves foráneas desactivadas (`migrations/env.py` no activa el PRAGMA), así que el DROP no toca a
las tablas que apuntan a estas. En otros motores no hace nada: las secuencias ya no reutilizan ids.
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = depends_on = None

TABLES = ("users", "patients", "studies", "samples")
# La columna id (no patient_id ni otras que terminan en id): empieza una línea del CREATE TABLE.
ID_COLUMN = re.compile(r"(?<=\n\t)id INTEGER NOT NULL(?=,)")
AUTO_ID = re.compile(r"(?<=\n\t)id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT(?=,)")
TABLE_PK = re.compile(r",\s*PRIMARY KEY \(id\)")


def _rebuild(table: str, change) -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    ddl = bind.scalar(sa.text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :t"), {"t": table})
    new_ddl = change(ddl)
    if new_ddl == ddl:
        return
    indexes = bind.execute(
        sa.text("SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = :t AND sql IS NOT NULL"),
        {"t": table},
    ).scalars().all()
    temporary = f"_{table}_0026"
    create = re.sub(r'^CREATE TABLE "?' + table + r'"?', f'CREATE TABLE "{temporary}"', new_ddl, count=1)
    op.execute(create)
    op.execute(f'INSERT INTO "{temporary}" SELECT * FROM "{table}"')
    op.execute(f'DROP TABLE "{table}"')
    op.execute(f'ALTER TABLE "{temporary}" RENAME TO "{table}"')
    for index in indexes:
        op.execute(index)


def _with_autoincrement(ddl: str) -> str:
    if "AUTOINCREMENT" in ddl:
        return ddl
    assert len(ID_COLUMN.findall(ddl)) == 1 and len(TABLE_PK.findall(ddl)) == 1, "Forma de tabla inesperada."
    return TABLE_PK.sub("", ID_COLUMN.sub("id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT", ddl, count=1), count=1)


def _without_autoincrement(ddl: str) -> str:
    if not AUTO_ID.search(ddl):
        return ddl
    body = AUTO_ID.sub("id INTEGER NOT NULL", ddl, count=1)
    closing = body.rindex(")")
    return body[:closing].rstrip() + ", \n\tPRIMARY KEY (id)\n" + body[closing:]


def upgrade() -> None:
    for table in TABLES:
        _rebuild(table, _with_autoincrement)


def downgrade() -> None:
    for table in TABLES:
        _rebuild(table, _without_autoincrement)
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DELETE FROM sqlite_sequence WHERE name IN ('users', 'patients', 'studies', 'samples')")
