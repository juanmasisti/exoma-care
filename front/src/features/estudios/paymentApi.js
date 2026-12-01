import { api } from '../../services/api.js'
const base = id => `/solicitudes-estudio/${id}/pagos`
export async function listPayments(id) { return (await api.get(base(id))).data }
export async function quotePayment(id, method, code) {
  return (await api.post(`${base(id)}/cotizaciones`, { method, coupon_code: code || null })).data
}
export async function startPayment(id, quote, key) {
  return (await api.post(`${base(id)}/${quote.method}`, { quote_id: quote.id }, { headers: { 'Idempotency-Key': key } })).data
}
export async function refreshPayment(id, attempt) { return (await api.post(`${base(id)}/${attempt}/conciliar`)).data }
export async function closePayment(id, attempt) { return (await api.post(`${base(id)}/${attempt}/cerrar`)).data }
export async function confirmCash(id, attempt, cents) {
  return (await api.post(`${base(id)}/${attempt}/confirmar-efectivo`, { received_cents: cents })).data
}
