from dataclasses import dataclass
from datetime import date


def fecha_id(dia: date) -> int:
    """Clave de dim_fecha: 2026-12-08 -> 20261208. Ordena igual que la fecha."""
    return dia.year * 10000 + dia.month * 100 + dia.day


@dataclass(frozen=True)
class Filtros:
    desde: date | None = None
    hasta: date | None = None
    provincia: str | None = None
