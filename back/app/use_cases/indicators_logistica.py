"""Indicadores de logística: pregunta 5, tiempo promedio por etapa y cuello de botella. Se mezcla en IndicatorsService."""
from app.domain.entities.indicators import Filtros
from app.domain.entities.indicators_logistica import ETAPAS_LOGISTICAS


class LogisticaIndicadores:
    repository = None  # lo pone IndicatorsService

    def tiempos_logisticos(self, filtros: Filtros):
        """Una fila por etapa con tramos terminados, en el orden del circuito; la más lenta es el cuello de botella.

        El promedio de una etapa con dos estados (pagado o autorizado) es horas totales sobre tramos, no el
        promedio de los promedios: así cada tramo pesa lo mismo.
        """
        por_estado = {(f["entidad"], f["estado"]): f for f in self.repository.tiempos_logisticos(filtros)}
        filas = []
        for numero, nombre, entidad, estados in ETAPAS_LOGISTICAS:
            encontradas = [por_estado[(entidad, estado)] for estado in estados if (entidad, estado) in por_estado]
            tramos = sum(f["tramos"] for f in encontradas)
            if tramos:
                horas = sum(f["horas_total"] or 0 for f in encontradas)
                filas.append({"etapa": numero, "nombre": nombre, "promedio_horas": round(horas / tramos, 1),
                              "tramos": tramos, "cuello_de_botella": False})
        if filas:
            max(filas, key=lambda fila: fila["promedio_horas"])["cuello_de_botella"] = True
        return filas
