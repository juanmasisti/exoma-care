import { api } from '../../services/api.js'

export async function getEstado() { return (await api.get('/indicadores/estado')).data }
export async function getRemuestreoPorCentro() { return (await api.get('/indicadores/remuestreo-por-centro')).data }
