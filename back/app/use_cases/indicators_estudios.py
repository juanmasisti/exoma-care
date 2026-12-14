"""Indicadores de estudios y pagos (Tomás): preguntas 1, 3, 6, 12 a 18 y 21. Se mezcla en IndicatorsService.

El back hace las cuentas y el front solo dibuja: cada método devuelve las filas listas para el gráfico.
Montos en centavos, como en la operativa; el front los divide por 100.
"""
from app.domain.entities.indicators import Filtros
from app.domain.entities.indicators_estudios import ETAPAS

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _porcentaje(parte, total) -> float:
    return round(100 * parte / total, 1) if total else 0.0


def _redondear(valor, decimales=1):
    return round(valor, decimales) if valor is not None else None


def _mes(fila) -> dict:
    return {"mes": f"{fila['anio']}-{fila['mes']:02d}", "etiqueta": f"{MESES[fila['mes'] - 1]} {fila['anio']}"}


def _mayor_primero(filas, campo):
    return sorted(filas, key=lambda fila: (-(fila[campo] or 0), fila.get("nombre") or fila.get("etiqueta") or ""))


class EstudiosPagosIndicadores:
    repository = None  # lo pone IndicatorsService

    def resumen_estudios_pagos(self, filtros: Filtros) -> dict:
        """Números grandes: estudios e ingresos del período y tiempo promedio de punta a punta."""
        estudios = self.repository.estudios_resumen(filtros)
        pagos = self.repository.pagos_resumen(filtros)
        return {"estudios": estudios["estudios"],
                "dias_punta_a_punta": _redondear(estudios["dias_punta_a_punta"]),
                "ingresos_usd_cents": pagos["ingresos_usd_cents"],
                "ingresos_ars_cents": pagos["ingresos_ars_cents"]}

    # Pregunta 1
    def estudios_por_mes(self, filtros: Filtros):
        return [{**_mes(fila), "estudios": fila["estudios"]} for fila in self.repository.estudios_por_mes(filtros)]

    def estudios_por_patologia(self, filtros: Filtros):
        filas = [{"codigo": f["codigo"], "nombre": f["nombre"], "estudios": f["estudios"]}
                 for f in self.repository.estudios_por_patologia(filtros)]
        return _mayor_primero(filas, "estudios")

    # Pregunta 3
    def embudo_estudios(self, filtros: Filtros):
        por_etapa = {fila["etapa_maxima"]: fila["estudios"] for fila in self.repository.estudios_por_etapa(filtros)}
        total = sum(por_etapa.values())
        if not total:
            return []
        filas = []
        for numero, nombre in ETAPAS:
            # Llegaron a esta etapa los que están en ella o más adelante.
            llegaron = sum(cantidad for etapa, cantidad in por_etapa.items() if etapa >= numero)
            filas.append({"etapa": numero, "nombre": nombre, "estudios": llegaron,
                          "porcentaje": _porcentaje(llegaron, total)})
        return filas

    # Pregunta 6
    def duracion_por_mes(self, filtros: Filtros):
        return [{**_mes(fila), "dias_promedio": _redondear(fila["dias_promedio"]), "estudios": fila["con_resultado"]}
                for fila in self.repository.estudios_por_mes(filtros) if fila["con_resultado"]]

    # Pregunta 12
    def ingresos_por_mes(self, filtros: Filtros):
        return [{**_mes(fila), "pagos": fila["pagos"], "paciente_usd_cents": fila["paciente_usd_cents"],
                 "obra_social_usd_cents": fila["obra_social_usd_cents"],
                 "usd_cents": fila["paciente_usd_cents"] + fila["obra_social_usd_cents"], "ars_cents": fila["ars_cents"]}
                for fila in self.repository.ingresos_por_mes(filtros)]

    # Pregunta 13
    def obras_sociales(self, filtros: Filtros):
        filas = self.repository.pagos_por_obra_social(filtros)
        total = sum(fila["pagos"] for fila in filas)
        return _mayor_primero([{"nombre": f["nombre"], "pagos": f["pagos"], "usd_cents": f["usd_cents"],
                                "porcentaje": _porcentaje(f["pagos"], total)} for f in filas], "pagos")

    # Pregunta 14
    def cobertura_por_obra_social(self, filtros: Filtros):
        filas = [{"nombre": f["nombre"], "pagos": f["pagos"],
                  "cobertura_promedio": _redondear(f["cobertura_promedio"]),
                  "paciente_promedio_usd_cents": round(f["paciente_promedio_usd_cents"] or 0),
                  "obra_social_promedio_usd_cents": round(f["obra_social_promedio_usd_cents"] or 0)}
                 for f in self.repository.pagos_por_obra_social(filtros) if f["cobertura_promedio"]]
        return _mayor_primero(filas, "cobertura_promedio")

    # Pregunta 15
    def coberturas(self, filtros: Filtros):
        filas = [{"nombre": f["nombre"], "solicitadas": f["solicitadas"], "autorizadas": f["autorizadas"],
                  "rechazadas": f["rechazadas"], "pendientes": f["pendientes"],
                  "porcentaje_rechazo": _porcentaje(f["rechazadas"], f["autorizadas"] + f["rechazadas"]),
                  "horas_promedio": _redondear(f["horas_promedio"])}
                 for f in self.repository.coberturas_por_obra_social(filtros)]
        return _mayor_primero(filas, "solicitadas")

    # Pregunta 16
    def medios_de_pago(self, filtros: Filtros):
        filas = self.repository.pagos_por_medio(filtros)
        total = sum(fila["pagos"] for fila in filas)
        return _mayor_primero([{"codigo": f["codigo"], "nombre": f["nombre"], "pagos": f["pagos"],
                                "usd_cents": f["usd_cents"], "porcentaje": _porcentaje(f["pagos"], total)}
                               for f in filas], "pagos")

    def cuotas(self, filtros: Filtros):
        filas = self.repository.pagos_por_cuotas(filtros)
        total = sum(fila["pagos"] for fila in filas)
        return [{"cuotas": f["cuotas"], "etiqueta": "1 pago" if f["cuotas"] == 1 else f"{f['cuotas']} cuotas",
                 "pagos": f["pagos"], "porcentaje": _porcentaje(f["pagos"], total)} for f in filas]

    # Pregunta 17
    def cupones_por_medico(self, filtros: Filtros):
        return _mayor_primero([{"etiqueta": f["etiqueta"], "especialidad": f["especialidad"], "cupones": f["cupones"],
                                "descuento_usd_cents": f["descuento_usd_cents"]}
                               for f in self.repository.cupones_por_medico(filtros)], "descuento_usd_cents")

    # Pregunta 18
    def ingresos_por_patologia(self, filtros: Filtros):
        return _mayor_primero([{"codigo": f["codigo"], "nombre": f["nombre"], "pagos": f["pagos"],
                                "usd_cents": f["usd_cents"], "ticket_promedio_usd_cents": round(f["usd_cents"] / f["pagos"])}
                               for f in self.repository.ingresos_por_patologia(filtros)], "usd_cents")

    # Pregunta 21
    def reanalisis_por_patologia(self, filtros: Filtros):
        filas = [{"codigo": f["codigo"], "nombre": f["nombre"], "reanalisis": f["reanalisis"],
                  "porcentaje": _porcentaje(f["reanalisis"], f["estudios"])}
                 for f in self.repository.estudios_por_patologia(filtros) if f["reanalisis"]]
        return _mayor_primero(filas, "reanalisis")
