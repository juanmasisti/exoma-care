import { api } from '../../services/api.js'

// Los filtros vacíos no viajan: así el back los toma como "sin filtro".
function params(filtros = {}) {
  return Object.fromEntries(Object.entries(filtros).filter(([, valor]) => valor))
}

export async function getIndicador(nombre, filtros) {
  return (await api.get(`/indicadores/${nombre}`, { params: params(filtros) })).data
}
export async function getEstado() { return (await api.get('/indicadores/estado')).data }
export async function getProvincias() { return (await api.get('/indicadores/provincias')).data }
// Solo super admin: vuelve a correr el ETL y devuelve la corrida nueva.
export async function actualizarDatos() { return (await api.post('/indicadores/actualizar')).data }
