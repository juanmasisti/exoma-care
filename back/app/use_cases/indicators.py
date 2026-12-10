from app.domain.interfaces.indicators_repository import IndicatorsRepository


class IndicatorsService:
    def __init__(self, repository: IndicatorsRepository):
        self.repository = repository

    def estado(self):
        return self.repository.ultima_corrida()

    def remuestreo_por_centro(self):
        filas = self.repository.muestras_por_centro()
        for fila in filas:
            fila["porcentaje"] = round(100 * fila["descartadas"] / fila["total"], 1)
        # El centro con más remuestreo arriba: es lo que el gerente quiere ver primero.
        return sorted(filas, key=lambda fila: fila["porcentaje"], reverse=True)
