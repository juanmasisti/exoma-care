"""Consultas de estudios y pagos (Tomás). Se mezcla en SQLAlchemyIndicatorsRepository.

Todas pasan por `filtrar`: fechas por la fecha del hecho y provincia por el centro del último turno del
estudio (un estudio sin turno no tiene provincia y queda fuera cuando se filtra por una).
"""
from sqlalchemy import case, func, select

from app.infrastructure.warehouse.models import (
    DimCentroModel, DimFechaModel, DimMedicoModel, DimMedioPagoModel, DimObraSocialModel, DimPatologiaModel,
    EstudioPatologiaModel, FactEstudioModel, FactPagoModel,
)


def _filtrar(consulta, columna_fecha, filtros):
    from app.infrastructure.warehouse.repository import filtrar  # evita el import circular
    return filtrar(consulta, columna_fecha, filtros)


def _contar_si(condicion):
    return func.sum(case((condicion, 1), else_=0))


INGRESO_USD = FactPagoModel.paciente_usd_cents + FactPagoModel.obra_social_usd_cents
# Los códigos de Apigen no distinguen mayúsculas (el catálogo DEMO usa "fabry" y las solicitudes "FABRY"),
# igual que la regla de Pompe urgente: se agrupan juntos.
CODIGO = func.upper(DimPatologiaModel.codigo)


class EstudiosPagosQueries:
    session = None  # la pone SQLAlchemyIndicatorsRepository

    # --- Estudios (fecha: día de la solicitud) ---

    def _estudios(self, *columnas):
        return (select(*columnas).select_from(FactEstudioModel)
                .outerjoin(DimCentroModel, DimCentroModel.id == FactEstudioModel.centro_id))

    def _filas_estudios(self, consulta, filtros):
        return self._filas(_filtrar(consulta, FactEstudioModel.fecha_id, filtros))

    def estudios_resumen(self, filtros):
        consulta = self._estudios(func.count(FactEstudioModel.id).label("estudios"),
                                  func.avg(FactEstudioModel.dias_punta_a_punta).label("dias_punta_a_punta"))
        return self._filas_estudios(consulta, filtros)[0]

    def estudios_por_mes(self, filtros):
        consulta = (self._estudios(DimFechaModel.anio, DimFechaModel.mes,
                                   func.count(FactEstudioModel.id).label("estudios"),
                                   func.avg(FactEstudioModel.dias_punta_a_punta).label("dias_promedio"),
                                   func.count(FactEstudioModel.dias_punta_a_punta).label("con_resultado"))
                    .join(DimFechaModel, DimFechaModel.id == FactEstudioModel.fecha_id)
                    .group_by(DimFechaModel.anio, DimFechaModel.mes)
                    .order_by(DimFechaModel.anio, DimFechaModel.mes))
        return self._filas_estudios(consulta, filtros)

    def estudios_por_patologia(self, filtros):
        consulta = (self._estudios(CODIGO.label("codigo"), func.max(DimPatologiaModel.nombre).label("nombre"),
                                   func.count(FactEstudioModel.id).label("estudios"),
                                   _contar_si(FactEstudioModel.es_reanalisis).label("reanalisis"))
                    .join(EstudioPatologiaModel, EstudioPatologiaModel.estudio_id == FactEstudioModel.id)
                    .join(DimPatologiaModel, DimPatologiaModel.id == EstudioPatologiaModel.patologia_id)
                    .group_by(CODIGO))
        return self._filas_estudios(consulta, filtros)

    def estudios_por_etapa(self, filtros):
        # Los reanálisis no pasan por turno, extracción ni envío: el embudo es de los estudios nuevos.
        consulta = (self._estudios(FactEstudioModel.etapa_maxima, func.count(FactEstudioModel.id).label("estudios"))
                    .where(FactEstudioModel.es_reanalisis.is_(False))
                    .group_by(FactEstudioModel.etapa_maxima))
        return self._filas_estudios(consulta, filtros)

    def coberturas_por_obra_social(self, filtros):
        consulta = (self._estudios(DimObraSocialModel.nombre,
                                   func.count(FactEstudioModel.id).label("solicitadas"),
                                   _contar_si(FactEstudioModel.cobertura_estado == "autorizada").label("autorizadas"),
                                   _contar_si(FactEstudioModel.cobertura_estado == "rechazada").label("rechazadas"),
                                   _contar_si(FactEstudioModel.cobertura_estado == "pendiente").label("pendientes"),
                                   func.avg(FactEstudioModel.horas_autorizacion).label("horas_promedio"))
                    .join(DimObraSocialModel, DimObraSocialModel.id == FactEstudioModel.obra_social_id)
                    .where(FactEstudioModel.cobertura_estado != "sin_cobertura")
                    .group_by(DimObraSocialModel.id))
        return self._filas_estudios(consulta, filtros)

    # --- Pagos (fecha: día del pago o de la autorización total) ---

    def _pagos(self, *columnas):
        return (select(*columnas).select_from(FactPagoModel)
                .join(FactEstudioModel, FactEstudioModel.id == FactPagoModel.estudio_id)
                .outerjoin(DimCentroModel, DimCentroModel.id == FactEstudioModel.centro_id))

    def _filas_pagos(self, consulta, filtros):
        return self._filas(_filtrar(consulta, FactPagoModel.fecha_id, filtros))

    def pagos_resumen(self, filtros):
        consulta = self._pagos(func.count(FactPagoModel.id).label("pagos"),
                               func.coalesce(func.sum(INGRESO_USD), 0).label("ingresos_usd_cents"),
                               func.coalesce(func.sum(FactPagoModel.paciente_ars_cents), 0).label("ingresos_ars_cents"))
        return self._filas_pagos(consulta, filtros)[0]

    def ingresos_por_mes(self, filtros):
        consulta = (self._pagos(DimFechaModel.anio, DimFechaModel.mes,
                                func.count(FactPagoModel.id).label("pagos"),
                                func.sum(FactPagoModel.paciente_usd_cents).label("paciente_usd_cents"),
                                func.sum(FactPagoModel.obra_social_usd_cents).label("obra_social_usd_cents"),
                                func.coalesce(func.sum(FactPagoModel.paciente_ars_cents), 0).label("ars_cents"))
                    .join(DimFechaModel, DimFechaModel.id == FactPagoModel.fecha_id)
                    .group_by(DimFechaModel.anio, DimFechaModel.mes)
                    .order_by(DimFechaModel.anio, DimFechaModel.mes))
        return self._filas_pagos(consulta, filtros)

    def pagos_por_obra_social(self, filtros):
        consulta = (self._pagos(DimObraSocialModel.nombre,
                                func.count(FactPagoModel.id).label("pagos"),
                                func.sum(INGRESO_USD).label("usd_cents"),
                                func.avg(FactPagoModel.cobertura_porcentaje).label("cobertura_promedio"),
                                func.avg(FactPagoModel.paciente_usd_cents).label("paciente_promedio_usd_cents"),
                                func.avg(FactPagoModel.obra_social_usd_cents).label("obra_social_promedio_usd_cents"))
                    .join(DimObraSocialModel, DimObraSocialModel.id == FactPagoModel.obra_social_id)
                    .group_by(DimObraSocialModel.id))
        return self._filas_pagos(consulta, filtros)

    def pagos_por_medio(self, filtros):
        consulta = (self._pagos(DimMedioPagoModel.codigo, DimMedioPagoModel.nombre,
                                func.count(FactPagoModel.id).label("pagos"),
                                func.sum(INGRESO_USD).label("usd_cents"))
                    .join(DimMedioPagoModel, DimMedioPagoModel.id == FactPagoModel.medio_pago_id)
                    .group_by(DimMedioPagoModel.id))
        return self._filas_pagos(consulta, filtros)

    def pagos_por_cuotas(self, filtros):
        consulta = (self._pagos(FactPagoModel.cuotas, func.count(FactPagoModel.id).label("pagos"))
                    .where(FactPagoModel.cuotas.is_not(None))
                    .group_by(FactPagoModel.cuotas).order_by(FactPagoModel.cuotas))
        return self._filas_pagos(consulta, filtros)

    def cupones_por_medico(self, filtros):
        consulta = (self._pagos(DimMedicoModel.etiqueta, DimMedicoModel.especialidad,
                                func.count(FactPagoModel.id).label("cupones"),
                                func.sum(FactPagoModel.descuento_cupon_usd_cents).label("descuento_usd_cents"))
                    .join(DimMedicoModel, DimMedicoModel.id == FactPagoModel.medico_cupon_id)
                    .where(FactPagoModel.descuento_cupon_usd_cents > 0)
                    .group_by(DimMedicoModel.id))
        return self._filas_pagos(consulta, filtros)

    def ingresos_por_patologia(self, filtros):
        consulta = (self._pagos(CODIGO.label("codigo"), func.max(DimPatologiaModel.nombre).label("nombre"),
                                func.count(FactPagoModel.id).label("pagos"),
                                func.sum(INGRESO_USD).label("usd_cents"))
                    .join(EstudioPatologiaModel, EstudioPatologiaModel.estudio_id == FactEstudioModel.id)
                    .join(DimPatologiaModel, DimPatologiaModel.id == EstudioPatologiaModel.patologia_id)
                    .group_by(CODIGO))
        return self._filas_pagos(consulta, filtros)
