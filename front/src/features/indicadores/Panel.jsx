// El marco de cada gráfico: título, explicación y los estados cargando, error y vacío.
export default function Panel({ id, titulo, descripcion, datos, error, children }) {
  return <section className="est-card ind-panel" aria-labelledby={id}>
    <h2 id={id}>{titulo}</h2>
    <p className="ind-descripcion">{descripcion}</p>
    {error ? <p role="alert" className="est-error">{error}</p>
      : !datos ? <p role="status">Cargando…</p>
        : !datos.length ? <p>No hay datos para los filtros elegidos.</p>
          : children}
  </section>
}
