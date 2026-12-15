"""POST /api/indicadores/actualizar: el super admin vuelve a correr el ETL desde la pantalla ("Actualizar datos").

Es la misma recarga completa que `python -m etl`: lee la operativa en solo lectura y rearma el warehouse.
Un candado evita dos corridas a la vez (la segunda recibe 409 en lugar de esperar).
"""
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.api.routes.indicators import EstadoResponse
from app.domain.entities.roles import UserRole
from app.infrastructure.warehouse.repository import SQLAlchemyIndicatorsRepository
from app.infrastructure.warehouse.session import warehouse_engine
from etl.__main__ import correr_etl
from etl.extract import origen_solo_lectura

router = APIRouter(prefix="/api/indicadores", tags=["indicadores"])
super_admin = require_roles(UserRole.SUPER_ADMIN)
_corriendo = Lock()


def get_origen():
    origen = origen_solo_lectura()
    try:
        yield origen
    finally:
        origen.dispose()  # una conexión de lectura por corrida, cerrada al terminar


def get_destino():
    return warehouse_engine


@router.post("/actualizar", response_model=EstadoResponse)
def actualizar(_=Depends(super_admin), origen=Depends(get_origen), destino=Depends(get_destino)):
    if not _corriendo.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ya se están actualizando los datos. Probá en unos segundos.")
    try:
        try:
            correr_etl(origen, destino)
        except Exception as error:  # correr_etl ya dejó la corrida con status "error" en etl_runs
            raise HTTPException(status_code=500, detail="No se pudieron actualizar los datos; el error quedó registrado "
                                                        "en la corrida del ETL.") from error
        with Session(destino) as session:
            return SQLAlchemyIndicatorsRepository(session).ultima_corrida()
    finally:
        _corriendo.release()
