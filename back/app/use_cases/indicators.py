from app.domain.entities.indicators import Filtros
from app.domain.interfaces.indicators_repository import IndicatorsRepository
from app.use_cases.indicators_clinica import DemandaClinicaIndicadores
from app.use_cases.indicators_estudios import EstudiosPagosIndicadores
from app.use_cases.indicators_logistica import LogisticaIndicadores


def porcentaje(parte, total) -> float:
    return round(100 * parte / total, 1) if total else 0.0


class IndicatorsService(EstudiosPagosIndicadores, DemandaClinicaIndicadores, LogisticaIndicadores):  # cada área suma su mezcla
    def __init__(self, repository: IndicatorsRepository):
        self.repository = repository

    def estado(self):
        return self.repository.ultima_corrida()

    def provincias(self):
        return self.repository.provincias()

    def resumen(self, filtros: Filtros):
        """Los números grandes de arriba. Cada área suma los suyos."""
        centros = self.repository.muestras_por_centro(filtros)
        muestras = sum(c["total"] for c in centros)
        return {"muestras": muestras, "tasa_remuestreo": porcentaje(sum(c["descartadas"] for c in centros), muestras),
                **self.resumen_estudios_pagos(filtros)}

    def remuestreo_por_centro(self, filtros: Filtros):
        filas = self.repository.muestras_por_centro(filtros)
        for fila in filas:
            fila["porcentaje"] = porcentaje(fila["descartadas"], fila["total"])
        # El centro con más remuestreo arriba: es lo que el gerente quiere ver primero.
        return sorted(filas, key=lambda fila: fila["porcentaje"], reverse=True)

    def resultados_por_patologia(self, filtros: Filtros):
        """Pregunta 20: % de positivos sobre los estudios que ya tienen resultado, por patología."""
        # Solo las patologías con algún resultado en el período: si no, el gráfico queda vacío sin aviso.
        filas = [fila for fila in self.repository.resultados_por_patologia(filtros) if fila["con_resultado"]]
        for fila in filas:
            fila["porcentaje"] = porcentaje(fila["positivos"], fila["con_resultado"])
        return filas

    def tiempos_bioinformaticos(self, filtros: Filtros):
        """Pregunta 5 (parte bio): horas promedio en área bioinformática y en análisis."""
        orden = ["en_area_bioinformatica", "en_analisis"]
        # Solo etapas con algún tramo terminado: un estudio que sigue en la etapa todavía no tiene horas.
        filas = [fila for fila in self.repository.tiempos_bioinformaticos(filtros) if fila["tramos"]]
        for fila in filas:
            fila["promedio_horas"] = round(fila["promedio_horas"], 2) if fila["promedio_horas"] is not None else 0.0
            fila["horas_total"] = round(fila["horas_total"], 2) if fila["horas_total"] is not None else 0.0
        return sorted(filas, key=lambda fila: orden.index(fila["estado"]) if fila["estado"] in orden else len(orden))

    def pompe_urgente(self, filtros: Filtros):
        """Pregunta 7: días promedio de la solicitud al resultado, Pompe urgente contra el resto."""
        grupos = {True: [], False: []}
        for fila in self.repository.tiempos_hasta_resultado(filtros):
            grupos[bool(fila["urgente"])].append(fila["dias"])
        return [{"grupo": nombre, "estudios": len(grupos[urgente]),
                 "dias_promedio": round(sum(grupos[urgente]) / len(grupos[urgente]), 1)}
                for urgente, nombre in ((True, "Pompe urgente"), (False, "Resto"))
                if grupos[urgente]]
