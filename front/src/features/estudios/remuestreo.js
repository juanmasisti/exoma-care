// Estados de la muestra vigente desde los que el administrativo puede pedir el remuestreo por falta de
// calidad. Espeja QUALITY_RESAMPLE_STATUSES del back: con el transportista, en un lote o en viaje, no.
export const QUALITY_RESAMPLE_STATUSES = ['ready_for_pickup', 'received']

export function canRequestQualityResample(sample) {
  return Boolean(sample?.is_current && QUALITY_RESAMPLE_STATUSES.includes(sample.status))
}
