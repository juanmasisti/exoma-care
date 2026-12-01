import { parsePesos } from './paymentMoney.js'
import { useEffect, useRef, useState } from 'react'
import { errorMessage } from '../../services/api.js'
import { listCoupons } from './api.js'
import { money, dateTime } from './format.js'
import { listPayments, quotePayment, startPayment, refreshPayment, closePayment, confirmCash } from './paymentApi.js'

const ars = cents => new Intl.NumberFormat('es-AR', { style: 'currency', currency: 'ARS', currencyDisplay: 'code' }).format(cents / 100)
const labels = { creando: 'Preparando pago', pendiente: 'Pendiente de cobro', confirmado: 'Pago confirmado', requiere_revision: 'En verificación', cerrado: 'Solicitud cerrada' }
const providerLabels = { approved: 'Aprobado', rejected: 'Rechazado', pending: 'Pendiente', in_process: 'En proceso', authorized: 'Autorizado, sin acreditar', refunded: 'Reembolsado', charged_back: 'Contracargo', cancelled: 'Cancelado', no_coincide: 'Requiere revisión' }
const issues = {
  creacion_incierta: 'Estamos verificando si se creó el enlace de pago. Actualizá el estado antes de volver a pagar.',
  cupon_pendiente_conciliacion: 'El descuento está reservado. Administración debe verificar el canje del cupón.',
  cierre_mp_pendiente_verificacion: 'El cierre requiere verificación de administración. No inicies otro pago.',
  cierre_preferencia_pendiente: 'El cobro está registrado; queda pendiente cerrar el enlace de pago.',
  cobro_duplicado: 'Se detectó más de un cobro. Contactá a administración para revisar la devolución.',
  pago_no_coincide: 'El pago recibido requiere revisión de administración.',
  reembolso_o_contracargo: 'Se informó un reembolso o contracargo. Administración debe revisar el caso.',
}
function QuoteSummary({ quote }) {
  return <dl className="est-dl">
    <dt>Importe neto en USD</dt><dd>{money(quote.net_usd_cents)}</dd>
    {quote.discount_usd_cents > 0 && <><dt>Descuento aplicado</dt><dd>{money(quote.discount_usd_cents)}</dd></>}
    <dt>Conversión aplicada</dt><dd>1 USD = {quote.rate} ARS</dd>
    <dt>Total a abonar</dt><dd><strong>{ars(quote.ars_cents)}</strong></dd>
  </dl>
}
export default function PaymentPanel({ study, patient, admin, onChanged }) {
  const [attempts, setAttempts] = useState(null)
  const [coupons, setCoupons] = useState([])
  const [couponError, setCouponError] = useState('')
  const [method, setMethod] = useState('mercadopago')
  const [code, setCode] = useState('')
  const [quote, setQuote] = useState(null)
  const [key, setKey] = useState('')
  const [received, setReceived] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const mounted = useRef(false)
  const change = useRef(onChanged)
  useEffect(() => { change.current = onChanged }, [onChanged])

  useEffect(() => {
    mounted.current = true
    let active = true
    listPayments(study.id).then(async data => {
      if (!active) return
      setAttempts(data)
      if (new URLSearchParams(window.location.search).get('pago') === 'retorno') {
        const pending = data.find(a => !['confirmado', 'cerrado'].includes(a.status))
        if (pending) {
          const updated = await refreshPayment(study.id, pending.id)
          if (!active) return
          setAttempts(data.map(a => a.id === updated.id ? updated : a))
          change.current?.()
        }
      }
    }).catch(failure => { if (active) setError(errorMessage(failure)) })
    return () => { active = false; mounted.current = false }
  }, [study.id])
  useEffect(() => {
    let active = true
    if (patient && !study.is_reanalysis && study.status === 'pendiente_pago') {
      listCoupons('paciente').then(data => { if (active) setCoupons(data) })
        .catch(failure => { if (active) setCouponError(errorMessage(failure)) })
    }
    return () => { active = false }
  }, [patient, study.id, study.is_reanalysis, study.status])

  async function run(action) {
    if (busy) return
    setBusy(true); setError('')
    try { await action() } catch (failure) { if (mounted.current) setError(errorMessage(failure)) }
    finally { if (mounted.current) setBusy(false) }
  }
  async function update(action) {
    const result = await action()
    if (!mounted.current) return
    setAttempts(current => [result, ...(current || []).filter(a => a.id !== result.id)])
    setQuote(null); setReceived(''); change.current?.()
  }
  const active = attempts?.find(a => !['confirmado', 'cerrado'].includes(a.status))
  const confirmed = attempts?.some(a => a.status === 'confirmado')
  return <section className="est-card" aria-label="Pago del estudio">
    <h2>Pago del estudio</h2>
    {error && <p role="alert" className="est-error">{error}</p>}
    {attempts === null ? <><p role="status">Consultando pagos…</p>{error && <button type="button" onClick={() => run(async () => setAttempts(await listPayments(study.id)))}>Reintentar consulta</button>}</> : <>
      {patient && study.status === 'pendiente_pago' && !active && !confirmed && <div className="est-inline-form">
        {!quote ? <>
          <label htmlFor="payment-method">Medio de pago</label>
          <select id="payment-method" value={method} disabled={busy} onChange={e => setMethod(e.target.value)}>
            <option value="mercadopago">Mercado Pago</option><option value="efectivo">Efectivo en el laboratorio</option>
          </select>
          <p className="est-help">{method === 'mercadopago' ? 'Elegí tu tarjeta y las cuotas disponibles en Mercado Pago. Las condiciones e intereses se muestran antes de pagar.' : 'Administración registrará el importe recibido cuando abones en el laboratorio.'}</p>
          {study.is_reanalysis ? <p className="est-help">El reanálisis ya incluye su descuento y no admite cupones.</p> : <>
            <label htmlFor="payment-coupon">Cupón de descuento (opcional)</label>
            <select id="payment-coupon" value={code} disabled={busy} onChange={e => setCode(e.target.value)}>
              <option value="">Sin cupón</option>{coupons.map(c => <option key={c.code} value={c.code}>{c.code} · {c.percentage}%</option>)}
            </select>
            {couponError && <p role="alert">{couponError} Podés continuar sin cupón.</p>}
          </>}
          <button type="button" className="est-primary" disabled={busy} onClick={() => run(async () => {
            const result = await quotePayment(study.id, method, code)
            if (mounted.current) { setQuote(result); setKey(crypto.randomUUID()) }
          })}>Consultar importe en pesos</button>
        </> : <>
          <QuoteSummary quote={quote} />
          <p className="est-help">Aceptá antes del {dateTime(quote.expires_at)}. Al confirmar, este importe queda reservado para tu pago.</p>
          <div className="est-actions">
            <button type="button" className="est-primary" disabled={busy} onClick={() => run(() => update(() => startPayment(study.id, quote, key)))}>{quote.ars_cents === 0 ? 'Confirmar sin cargo' : method === 'efectivo' ? 'Elegir pago en efectivo' : 'Preparar pago con Mercado Pago'}</button>
            <button type="button" disabled={busy} onClick={() => setQuote(null)}>Volver</button>
          </div>
        </>}
      </div>}
      {!attempts.length && !patient && <p className="est-help">El paciente todavía no eligió un medio de pago.</p>}
      {attempts.map(a => <article key={a.id} className="payment-attempt">
        <h3>{a.method === 'efectivo' ? 'Efectivo' : 'Mercado Pago'} · {labels[a.status] || a.status}</h3>
        <QuoteSummary quote={a.quote} />
        {a.confirmed_at && <p>Confirmado el {dateTime(a.confirmed_at)}.</p>}
        {a.method === 'efectivo' && a.status === 'pendiente' && <p className="est-help">El estudio se habilitará cuando administración confirme el cobro.</p>}
        {a.issues.map(i => <p key={i} role="status" className="est-note">{issues[i] || 'Este pago requiere revisión de administración.'}</p>)}
        {a.payments.map(p => <p key={p.id} className="est-help">Pago {p.id}: {providerLabels[p.status] || 'En verificación'}{p.installments ? ` · ${p.installments} cuota(s)` : ''}</p>)}
        <div className="est-actions">
          {patient && a.checkout_url && <a className="est-primary" href={a.checkout_url}>Ir a Mercado Pago</a>}
          {a.status !== 'cerrado' && <button type="button" disabled={busy} onClick={() => run(() => update(() => refreshPayment(study.id, a.id)))}>Actualizar estado</button>}
          {!['confirmado', 'cerrado'].includes(a.status) && <button type="button" disabled={busy} onClick={() => run(() => update(() => closePayment(study.id, a.id)))}>{a.method === 'efectivo' ? 'Cancelar solicitud de efectivo' : 'Solicitar cierre del enlace'}</button>}
        </div>
        {admin && a.method === 'efectivo' && a.status === 'pendiente' && <form className="est-inline-form" onSubmit={e => {
          e.preventDefault(); run(() => update(() => confirmCash(study.id, a.id, parsePesos(received))))
        }}>
          <label htmlFor={`cash-${a.id}`}>Importe recibido en ARS (sin separador de miles)</label>
          <input id={`cash-${a.id}`} inputMode="decimal" value={received} disabled={busy} onChange={e => setReceived(e.target.value)} placeholder="Ej. 500000,00" />
          <p className="est-help">Confirmá únicamente después de recibir el total de {ars(a.quote.ars_cents)}.</p>
          <button type="submit" className="est-primary" disabled={busy || parsePesos(received) !== a.quote.ars_cents}>Confirmar cobro</button>
        </form>}
      </article>)}
    </>}
    {busy && <p role="status">Procesando…</p>}
  </section>
}
