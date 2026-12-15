import { api } from '../../../services/api.js'

const BASE = '/paciente/medicos'

export async function listMyPhysicians() { return (await api.get(BASE)).data }
export async function grantPhysicianAccess(physicianId) { await api.put(`${BASE}/${physicianId}`) }
export async function revokePhysicianAccess(physicianId) { await api.delete(`${BASE}/${physicianId}`) }
