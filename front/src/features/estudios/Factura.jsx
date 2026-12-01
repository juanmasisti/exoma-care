import { useEffect, useState } from 'react'
import { AlertCircle, Download, RotateCcw } from 'lucide-react'
import { errorMessage } from '../../services/api.js'
import { descargarFacturaPdf, getFactura, reintentarFactura } from './facturaApi.js'
import { ars } from './paymentMoney.js'

const numero = f => `${String(f.punto_venta).padStart(5, '0')}-${String(f.numero).padStart(8, '0')}`
const fecha = value => value.split('-').reverse().join('/')

export default function Factura({ studyId, admin }) {
  // useState guarda un dato del componente; cuando cambia, React vuelve a dibujar la tarjeta.
  const [factura, setFactura] = useState(null)
  const [sinFactura, setSinFactura] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // useEffect corre después de dibujar: acá pide la factura al back cuando se abre el estudio.
  useEffect(() => {
    // active evita guardar la respuesta si el usuario ya se fue de la pantalla.
    let active = true
    getFactura(studyId).then((data) => { if (active) setFactura(data) })
      .catch((failure) => {
        if (!active) return
        // 404: el pago no generó factura (por ejemplo, importe cero); la tarjeta no se muestra.
        if (failure.response?.status === 404) setSinFactura(true)
        else setError(errorMessage(failure))
      })
    return () => { active = false }
  }, [studyId])

  // async/await espera la respuesta del back sin congelar la pantalla.
  async function run(action) {
    setBusy(true); setError('')
    try { await action() } catch (failure) { setError(errorMessage(failure)) } finally { setBusy(false) }
  }

  if (sinFactura) return null
  return <section className="est-card">
    <h2>Factura</h2>
    {error && <div role="alert" className="est-error"><AlertCircle size={15} aria-hidden="true" /><p>{error}</p></div>}
    {!factura ? !error && <p role="status" className="est-loading">Cargando factura...</p>
      : factura.status === 'emitida' ? <>
        <dl className="est-dl">
          <dt>Factura C</dt><dd>{numero(factura)}</dd>
          <dt>CAE</dt><dd>{factura.cae}</dd>
          <dt>Vencimiento del CAE</dt><dd>{fecha(factura.vencimiento_cae)}</dd>
          <dt>Importe</dt><dd><strong>{ars(factura.amount_ars_cents)}</strong></dd>
        </dl>
        <p className="est-help">Comprobante de prueba, sin validez fiscal.</p>
        <div className="est-actions">
          <button type="button" className="est-primary" disabled={busy} onClick={() => run(() => descargarFacturaPdf(studyId))}>
            <Download size={16} aria-hidden="true" />Descargar factura
          </button>
        </div>
      </>
      : factura.status === 'error' ? <>
        <div role="alert" className="est-error"><AlertCircle size={15} aria-hidden="true" /><p>No se pudo emitir la factura en ARCA. El pago está registrado.</p></div>
        {admin ? <div className="est-actions">
          <button type="button" className="est-primary" disabled={busy} onClick={() => run(async () => setFactura(await reintentarFactura(studyId)))}>
            <RotateCcw size={14} aria-hidden="true" />{busy ? 'Reintentando...' : 'Reintentar'}
          </button>
        </div> : <p className="est-help">Si necesitás la factura, contactá a administración.</p>}
      </>
      : <p className="est-help" style={{ margin: 0 }}>La factura se está emitiendo. Recargá la página en unos minutos.</p>}
  </section>
}
