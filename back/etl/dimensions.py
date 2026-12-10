from datetime import date, timedelta

from sqlalchemy import text

from app.domain.entities.indicators import fecha_id
from app.infrastructure.warehouse.models import DimCentroModel, DimFechaModel

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def cargar_dim_fecha(session, desde: date, hasta: date):
    # Todos los días del rango, aunque no haya datos: así los gráficos por día muestran los ceros.
    for n in range((hasta - desde).days + 1):
        dia = desde + timedelta(days=n)
        session.add(DimFechaModel(id=fecha_id(dia), fecha=dia, anio=dia.year, trimestre=(dia.month - 1) // 3 + 1,
                                  mes=dia.month, nombre_mes=MESES[dia.month - 1], dia_semana=DIAS[dia.weekday()]))


def cargar_dim_centro(session) -> dict[int, int]:
    """Devuelve id del centro en la operativa -> id en el warehouse."""
    filas = session.execute(text(
        "SELECT c.id, c.name, c.city, p.name AS provincia "
        "FROM stg_extraction_centers c JOIN stg_provinces p ON p.id = c.province_id"))
    claves = {}
    for fila in filas:
        centro = DimCentroModel(centro_origen_id=fila.id, nombre=fila.name, ciudad=fila.city, provincia=fila.provincia)
        session.add(centro)
        session.flush()  # para tener centro.id
        claves[fila.id] = centro.id
    return claves
