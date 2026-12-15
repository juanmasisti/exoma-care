from sqlalchemy import create_engine

from app.config import get_settings


def origen_solo_lectura():
    # mode=ro: si el ETL intenta escribir en la base operativa, SQLite lo rechaza.
    ruta = get_settings().database_url.removeprefix("sqlite:///")
    return create_engine(f"sqlite:///file:{ruta}?mode=ro&uri=true")
