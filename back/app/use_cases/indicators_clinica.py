"""Indicadores de demanda clínica (Juanma): preguntas 2 y 4. Se mezcla en IndicatorsService.

El back hace las cuentas y el front solo dibuja: cada método devuelve las filas listas para el gráfico.
"""
from app.domain.entities.indicators import Filtros
from app.domain.entities.indicators_clinica import RANGOS_EDAD, TOPE_MEDICOS, TOPE_PATOLOGIAS


class DemandaClinicaIndicadores:
    repository = None  # lo pone IndicatorsService

    # Pregunta 2
    def estudios_por_medico(self, filtros: Filtros):
        """Ranking de médicos solicitantes: el que más pide arriba; a igual cantidad, por número de médico."""
        filas = sorted(self.repository.estudios_por_medico(filtros),
                       key=lambda fila: (-fila["estudios"], fila["medico_origen_id"]))
        return [{"etiqueta": f["etiqueta"], "especialidad": f["especialidad"], "estudios": f["estudios"],
                 "reanalisis": f["reanalisis"]} for f in filas[:TOPE_MEDICOS]]

    # Pregunta 4
    def patologias_por_edad(self, filtros: Filtros):
        """Una fila por patología (las más pedidas) con un campo por rango de edad, para barras agrupadas.

        `total` es la cantidad de estudios que pidieron esa patología: cada estudio tiene un solo rango de
        edad, así que sumar los rangos de una patología no cuenta dos veces. Sumar entre patologías sí.
        """
        patologias = {}
        for fila in self.repository.estudios_por_patologia_y_edad(filtros):
            patologia = patologias.setdefault(fila["codigo"], {
                "codigo": fila["codigo"], "nombre": fila["nombre"], "total": 0,
                **{campo: 0 for campo in RANGOS_EDAD.values()}})
            patologia[RANGOS_EDAD[fila["rango_edad"]]] += fila["estudios"]
            patologia["total"] += fila["estudios"]
        filas = sorted(patologias.values(), key=lambda fila: (-fila["total"], fila["nombre"]))
        return filas[:TOPE_PATOLOGIAS]
