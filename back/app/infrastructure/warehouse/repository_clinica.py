"""Consultas de demanda clínica (Juanma): preguntas 2 y 4. Se mezcla en SQLAlchemyIndicatorsRepository.

Grano: una fila de fact_estudio es un estudio solicitado. Fecha = día de la solicitud; provincia = la del
centro del último turno, como en el resto de los indicadores de estudios.
"""
from sqlalchemy import case, distinct, func, select

from app.infrastructure.warehouse.models import (
    DimCentroModel, DimMedicoModel, DimPacienteModel, DimPatologiaModel, EstudioPatologiaModel, FactEstudioModel,
)

# Mismo criterio que estudios y pagos: "fabry" y "FABRY" son la misma patología.
CODIGO = func.upper(DimPatologiaModel.codigo)


def _filtrar(consulta, filtros):
    from app.infrastructure.warehouse.repository import filtrar  # evita el import circular
    return filtrar(consulta, FactEstudioModel.fecha_id, filtros)


class DemandaClinicaQueries:
    session = None  # la pone SQLAlchemyIndicatorsRepository

    def _estudios(self, *columnas):
        return (select(*columnas).select_from(FactEstudioModel)
                .outerjoin(DimCentroModel, DimCentroModel.id == FactEstudioModel.centro_id))

    def estudios_por_medico(self, filtros):
        """Pregunta 2: estudios solicitados por cada médico. Sin "Sin médico informado": no es un médico."""
        consulta = (self._estudios(DimMedicoModel.medico_origen_id, DimMedicoModel.etiqueta,
                                   DimMedicoModel.especialidad,
                                   func.count(FactEstudioModel.id).label("estudios"),
                                   func.sum(case((FactEstudioModel.es_reanalisis, 1), else_=0)).label("reanalisis"))
                    .join(DimMedicoModel, DimMedicoModel.id == FactEstudioModel.medico_id)
                    .where(DimMedicoModel.medico_origen_id.is_not(None))
                    .group_by(DimMedicoModel.id))
        return self._filas(_filtrar(consulta, filtros))

    def estudios_por_patologia_y_edad(self, filtros):
        """Pregunta 4: estudios por patología y rango de edad.

        El puente repite el estudio una vez por patología; COUNT(DISTINCT) evita contarlo dos veces dentro
        de la misma patología (por ejemplo, si pidió "fabry" y "FABRY"). Entre patologías sí se repite: un
        estudio con Fabry y Pompe suma uno en cada una.
        """
        consulta = (self._estudios(CODIGO.label("codigo"), func.max(DimPatologiaModel.nombre).label("nombre"),
                                   DimPacienteModel.rango_edad,
                                   func.count(distinct(FactEstudioModel.id)).label("estudios"))
                    .join(EstudioPatologiaModel, EstudioPatologiaModel.estudio_id == FactEstudioModel.id)
                    .join(DimPatologiaModel, DimPatologiaModel.id == EstudioPatologiaModel.patologia_id)
                    .join(DimPacienteModel, DimPacienteModel.id == FactEstudioModel.paciente_id)
                    .group_by(CODIGO, DimPacienteModel.rango_edad))
        return self._filas(_filtrar(consulta, filtros))
