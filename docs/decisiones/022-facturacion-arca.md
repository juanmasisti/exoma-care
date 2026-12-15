# Factura electrónica con ARCA

Fecha: 01/12/2026. Facturación (Ivo), enganchada al pago de Tomás. Todo funciona en **modo desarrollo**:
las facturas no tienen validez fiscal.

## Qué se hizo

- Al confirmarse un pago (efectivo o Mercado Pago), `settle()` llama a `EmitirFactura.por_pago`, que emite
  una **Factura C** en ARCA con Afip SDK (`afip.py`) y la guarda en la tabla `invoices` (migración `0023`).
- Capas: `InvoiceIssuer` e `InvoiceRepository` en el dominio; `AfipSdkInvoiceIssuer` (`arca_client.py`) y
  `SqlAlchemyInvoiceRepository` en infraestructura; `EmitirFactura` en `use_cases/invoices.py`.
- Endpoints `GET .../factura`, `GET .../factura/pdf` y `POST .../factura/reintentar` (ver [pagos](../pagos.md#factura-electrónica)).
- Tarjeta **Factura** en el detalle del estudio (`front/src/features/estudios/Factura.jsx`).

## Qué se decidió

- **Factura C** (11), concepto servicios, receptor consumidor final (5) identificado por DNI, en pesos
  (`payment_quotes.ars_cents`): no discrimina IVA y es la más simple para la demo. `CondicionIVAReceptorId`
  se manda siempre (según la RG 5616, obligatorio desde el 1/12/2026; dato tomado de la guía, a confirmar con ARCA).
- **Afip SDK en modo dev** con el CUIT de prueba `20409378472`: no hace falta certificado propio. Solo se
  factura si hay `AFIP_ACCESS_TOKEN` y `AFIP_ENVIRONMENT=dev`; si no, el sistema funciona igual, sin facturar.
  El token vive solo en `back/.env` y nunca aparece en mensajes de error.
- **Best effort, no rompe el pago**: la factura se emite después del commit del pago. Si ARCA falla o el DNI
  no es numérico, queda en `error` (si el DNI falta, queda `pendiente`: ver riesgos); si falla algo inesperado, se registra en el log. En todos los casos el
  pago sigue confirmado. Administración reintenta desde la pantalla.
- **Una factura por pago**: restricción única en `invoices.operation_id`. Un pago con importe 0 (cupón o
  cobertura total) no se factura.
- Se hace **commit antes de llamar a ARCA** para no tener la transacción abierta durante la llamada externa.
- **Reintento sin carreras**: un `UPDATE ... WHERE status='error'` toma la factura antes de llamar a ARCA;
  si dos administrativos reintentan a la vez, solo uno llega.
- **Fechas, en hora argentina** (`TIMEZONE` de logística): las del servicio (`FchServDesde`, `FchServHasta`)
  son las del pago, así un pago a las 22 h no se factura con el día siguiente. La del comprobante (`CbteFch`)
  y el vencimiento del pago (`FchVtoPago`) son las del día en que se emite: ARCA rechaza un comprobante con
  fecha anterior al último del punto de venta (en dev el CUIT de prueba es compartido) y un vencimiento
  anterior a `CbteFch`. Así, un reintento al día siguiente no vuelve a fallar por la fecha.

- **PDF con la plantilla `invoice-c` de Afip SDK** (`createPDF` de afip.py): se pide al descargar, se baja
  el archivo del link (vence a las 24 h, no se guarda) y se devuelven esos bytes. Si Afip SDK falla o no hay
  facturación configurada, se devuelve el PDF simple de fpdf2: la descarga no se rompe. Emisor con datos
  ficticios de demo en `config.py`; condición de venta "Contado" (efectivo) u "Otra" (Mercado Pago); período
  facturado = día del pago y vencimiento = día de emisión, igual que lo mandado a ARCA.
  El período sale de `invoices.created_at`, que se crea milisegundos después del pago: solo difiere de
  lo enviado a ARCA si el pago se confirma justo antes de medianoche.

## Riesgos y pendientes

- **Duplicado al reintentar**: `createNextVoucher` toma el próximo número. Si ARCA autorizó la factura pero no
  llegamos a guardar el CAE (timeout o caída), reintentar emite otra. Antes de reintentar habría que consultar
  con `getLastVoucher`/`getVoucherInfo`; para la demo queda anotado.
- **Factura trabada en `pendiente`**: si el servidor se cae durante la llamada a ARCA, o falla algo inesperado
  (que no sea un error de ARCA ni un DNI inválido), la factura queda `pendiente` y el reintento (solo para
  `error`) no la toma; en el reintento, además, la API responde 500. Se resuelve a mano; reintentarla sin consultar
  ARCA podría duplicarla.
- **En producción** cambia: certificado digital propio, CUIT y punto de venta reales de la clínica,
  `AFIP_ENVIRONMENT` de producción, la condición frente al IVA real de la clínica (puede no ser Factura C) y el
  QR que exige ARCA en el PDF.
