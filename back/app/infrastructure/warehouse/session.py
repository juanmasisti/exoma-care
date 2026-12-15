from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


# Base propia: así Alembic no ve estas tablas y no arma migraciones para el warehouse.
class WarehouseBase(DeclarativeBase):
    pass


WAREHOUSE_URL = get_settings().warehouse_database_url
warehouse_engine = create_engine(WAREHOUSE_URL, connect_args={"check_same_thread": False})
WarehouseSession = sessionmaker(bind=warehouse_engine, autoflush=False, expire_on_commit=False)


def get_warehouse_session():
    with WarehouseSession() as session:
        yield session
