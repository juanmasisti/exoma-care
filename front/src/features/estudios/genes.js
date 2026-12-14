// Genes de una solicitud: los del catálogo de las patologías elegidas (sin repetir) más los agregados a mano.
// En un reanálisis se descartan los que ya se analizaron en ese exoma.
export function selectedGenes({ catalog, codes, extraGenes, analyzed = new Set() }) {
  const symbols = new Set()
  for (const item of catalog || []) if (codes.includes(item.code)) item.genes.forEach((gene) => symbols.add(gene))
  const pathologyGenes = [...symbols]
  const catalogGenes = pathologyGenes.filter((gene) => !analyzed.has(gene))
  const skippedGenes = pathologyGenes.filter((gene) => analyzed.has(gene))
  const extras = extraGenes.filter((gene) => !catalogGenes.includes(gene))
  return { catalogGenes, skippedGenes, extras, totalGenes: catalogGenes.length + extras.length }
}
