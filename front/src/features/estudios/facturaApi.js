import { api } from '../../services/api.js'

const base = id => `/solicitudes-estudio/${id}/factura`

export async function getFactura(id) { return (await api.get(base(id))).data }
export async function reintentarFactura(id) { return (await api.post(`${base(id)}/reintentar`)).data }

// Se descarga por axios y no con un link común porque el token de sesión viaja en el header.
export async function descargarFacturaPdf(id) {
  try {
    // responseType blob pide el PDF como archivo binario y no como texto.
    const { data } = await api.get(`${base(id)}/pdf`, { responseType: 'blob' })
    // Se crea una URL temporal al archivo y un link invisible al que se le hace clic para que el navegador lo baje.
    const url = window.URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = `factura-estudio-${id}.pdf`
    document.body.appendChild(link)
    link.click()
    link.remove()
    // Se libera la URL en el paso siguiente: hacerlo enseguida puede cortar la descarga en algunos navegadores.
    setTimeout(() => window.URL.revokeObjectURL(url), 0)
  } catch (failure) {
    // Con blob el error también llega como archivo: se lee como JSON para mostrar el mensaje del back.
    const body = failure.response?.data
    if (body instanceof Blob) {
      try { failure.response.data = JSON.parse(await body.text()) } catch { /* sin detail: queda el mensaje genérico */ }
    }
    throw failure
  }
}
