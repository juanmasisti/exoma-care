// Estados de la muestra vigente desde los que el administrativo puede pedir el remuestreo por falta de
// calidad. Espeja SAMPLE_TRANSITIONS del back: en lote o con el transportista, no.
export const QUALITY_RESAMPLE_STATUSES = ['ready_for_pickup', 'received', 'in_transit_to_sequencing_lab']

export function canRequestQualityResample(sample) {
  return Boolean(sample?.is_current && QUALITY_RESAMPLE_STATUSES.includes(sample.status))
}
