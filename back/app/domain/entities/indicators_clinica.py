"""Reglas de la demanda clínica (preguntas 2 y 4) que comparten el ETL y los indicadores."""

SIN_INFORMACION = "Sin información"

# Rango de edad al solicitar el estudio -> campo de la respuesta de /patologias-por-edad, en el orden del gráfico.
RANGOS_EDAD = {
    "0-5": "edad_0_5",
    "6-11": "edad_6_11",
    "12-17": "edad_12_17",
    "18-39": "edad_18_39",
    "40-59": "edad_40_59",
    "60+": "edad_60_mas",
    SIN_INFORMACION: "edad_sin_informacion",
}

# Cuántas filas entran en cada gráfico sin que se pisen las etiquetas.
TOPE_MEDICOS = 10
TOPE_PATOLOGIAS = 8
