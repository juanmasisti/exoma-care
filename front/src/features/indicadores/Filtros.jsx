import { useEffect, useState } from 'react'
import { getProvincias } from './api.js'

export default function Filtros({ filtros, onCambio }) {
  const [provincias, setProvincias] = useState([])

  useEffect(() => { getProvincias().then(setProvincias).catch(() => setProvincias([])) }, [])

  const cambiar = (campo) => (evento) => onCambio({ ...filtros, [campo]: evento.target.value })

  return <form className="ind-filtros" aria-label="Filtros de los indicadores" onSubmit={(e) => e.preventDefault()}>
    <div><label htmlFor="ind-desde">Desde</label>
      <input id="ind-desde" type="date" value={filtros.desde} max={filtros.hasta || undefined} onChange={cambiar('desde')} /></div>
    <div><label htmlFor="ind-hasta">Hasta</label>
      <input id="ind-hasta" type="date" value={filtros.hasta} min={filtros.desde || undefined} onChange={cambiar('hasta')} /></div>
    <div><label htmlFor="ind-provincia">Provincia</label>
      <select id="ind-provincia" value={filtros.provincia} onChange={cambiar('provincia')}>
        <option value="">Todas</option>
        {provincias.map((provincia) => <option key={provincia}>{provincia}</option>)}
      </select></div>
  </form>
}
