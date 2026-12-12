# Pagos con Mercado Pago y efectivo


## Flujo

El presupuesto y las operaciones contables permanecen en **USD**. El backend aplica cobertura y cupón, convierte el saldo a **ARS** y guarda una cotización. El navegador no decide el importe.

1. El paciente elige Mercado Pago o efectivo y consulta el total en pesos.
2. Revisa descuento, tasa y total ARS. Tiene 30 minutos para aceptar.
3. Al aceptar, quedan reservados presupuesto y cupón. El importe aceptado se conserva aunque cambie la tasa; en efectivo no es necesario llegar a caja dentro de esos 30 minutos.
4. En Mercado Pago abre Checkout Pro, elige medio y cuotas disponibles. Exoma Care no guarda tarjetas ni cobra cada cuota; las condiciones e intereses corresponden al proveedor.
5. En efectivo, administración de laboratorio o superadministración registra el total exacto recibido. El gerente médico no confirma cobros.
6. La confirmación habilita el estudio una sola vez. Los reanálisis van directamente a bioinformática. La cobertura del 100 % mantiene el circuito existente sin cobro al paciente.

Ejemplo con tasa ficticia de prueba 1000 ARS/USD: USD 500, cobertura 50 % y cupón 20 % sobre el saldo → USD 200 → ARS 200.000. Se usan Decimal, centavos y redondeo comercial. La tasa se configura; no se consulta una cotización financiera.

## Persistencia y recuperación

La migración **0021**, posterior a 0020, agrega:

| Tabla | Contenido |
|---|---|
| payment_quotes | Presupuesto, descuento, tasa, importe ARS y vencimiento de oferta |
| payment_attempts | Medio, estado, reserva, checkout, operación e incidencias |
| provider_payments | Evidencia mínima del proveedor: estado, importe, moneda y cuotas |
| payment_events | Notificaciones procesadas |

Existe un único intento activo por presupuesto y una reserva por cupón. La misma cotización o clave de idempotencia recupera el intento. Confirmar efectivo dos veces no duplica la operación.

El webhook verifica la firma y consulta el pago al proveedor. Solo acepta referencia, importe, moneda ARS, vendedor y ambiente de prueba coincidentes. **Volver al sitio no confirma el cobro**. Actualizar estado consulta el proveedor, incluso después de reiniciar el servidor.

Si se perdió la respuesta al crear checkout, se busca la preferencia existente sin repetir el POST. Un rechazo no libera el presupuesto porque el checkout todavía puede permitir otro pago. Si no puede demostrarse un cierre seguro sin pagos en curso, se conserva la reserva y se muestra revisión pendiente; no se permite cambiar a efectivo. No hay anulación forzada local.

Reembolsos, contracargos y cobros duplicados dejan incidencias. Administración los resuelve financieramente en Mercado Pago, sin revertir automáticamente pasos clínicos.

### Cupones

Se verifica propietario y porcentaje antes de reservar; se canjea después del cobro. Si falla el canje después de aprobar el pago, se respeta el descuento y se habilita el estudio, dejando el cupón bloqueado y una incidencia.

Actualizar estado concilia por lectura: si el cupón reservado aparece usado por ese paciente, confirma su uso local. Nunca repite una escritura de resultado desconocido. Si sigue incierto, administración debe investigar con el proveedor; no se cobra nuevamente. La relación con el estudio es local: el proveedor no recibe el ID del intento.

Un cupón de 100 % exige confirmar el canje antes de habilitar; no abre Mercado Pago.

El antiguo POST `/api/solicitudes-estudio/{id}/pago` devuelve **410**. La simulación queda exclusivamente para seeders/pruebas y se conservan los históricos.

## Configuración

Completar **back/.env**, sin subir credenciales:

```dotenv
MP_ENVIRONMENT=test
MP_ACCESS_TOKEN=
MP_COLLECTOR_ID=
MP_WEBHOOK_SECRET=
PAYMENTS_USD_ARS_RATE=1000
PAYMENTS_QUOTE_TTL_MINUTES=30
PAYMENTS_PUBLIC_FRONTEND_URL=https://TU-DOMINIO
PAYMENTS_PUBLIC_BACKEND_URL=https://TU-DOMINIO
```

1000 es una tasa ficticia de ejemplo. No existe tasa predeterminada: sin una válida no se cotiza. Reiniciar el backend al cambiarla; los intentos aceptados conservan su valor.

Solo se habilita ambiente test. No hace falta Public Key en el frontend: se abre la URL de checkout. El prefijo del token por sí solo no identifica el ambiente.

El checkout se abre con `init_point` de la preferencia, en `www.mercadopago.com.ar`, y ahí se inicia sesión con el **comprador de prueba**. Con cuentas de prueba, `sandbox_init_point` no deja iniciar esa sesión. Sigue sin haber dinero real: el vendedor es una cuenta de prueba y la conciliación exige que lo sea cuando el pago llega con `live_mode=true`.

### Cuentas de prueba

1. En [Mercado Pago Developers](https://www.mercadopago.com.ar/developers/), abrir Tus integraciones y crear una aplicación Checkout Pro.
2. Copiar el Access Token de prueba a MP_ACCESS_TOKEN.
3. En Cuentas de prueba, identificar el vendedor y copiar su **User ID** a MP_COLLECTOR_ID. Crear un comprador diferente del mismo país, Argentina.
4. Guardar sus datos de acceso y código de verificación. Usar las tarjetas y escenarios de prueba oficiales.

Un token de pruebas puede comenzar con APP_USR. Referencia: [cuentas y tarjetas de prueba](https://www.mercadopago.com.ar/developers/es/docs/checkout-pro-preferences/test-accounts).

### URL HTTPS local

Para la demo puede usarse un único túnel al frontend: Vite ya reenvía /api al backend en 8000, incluido el webhook.

1. Instalar cloudflared según [Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
2. En una terminal ejecutar:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:5173
   ```
3. Poner la URL HTTPS obtenida en **ambas** variables PAYMENTS_PUBLIC_*_URL, sin barra final.
4. Desde front, iniciar Vite en Git Bash permitiendo el hostname exacto:
   ```bash
   __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=TU-HOST.trycloudflare.com npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
   ```
5. En Mercado Pago → Webhooks → Configurar notificaciones, registrar el evento Pagos para las pruebas en:
   `https://TU-HOST.trycloudflare.com/api/webhooks/mercadopago`.
   Copiar la clave de firma a MP_WEBHOOK_SECRET y reiniciar el backend.
6. Entrar a Exoma Care desde la **URL pública** antes de pagar, para conservar la sesión al volver. Mantener abiertos backend, frontend y túnel.

Si cambia la URL temporal, actualizar variables, hostname y webhook. No colocar una pantalla de autenticación del túnel delante del webhook. Referencia: [notificaciones y firma](https://www.mercadopago.com.ar/developers/es/docs/checkout-pro-preferences/payment-notifications).

## Migración y prueba manual

Respaldar la base con los servicios detenidos. Desde back:

```bash
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m alembic current
bash dev.sh
```

La revisión esperada es 0021. No se necesitan dependencias nuevas. El downgrade se bloquea si hay intentos registrados para conservar evidencia financiera. Reutilizar usuarios del seed compartido y crear estudios nuevos: los ya pagados no admiten otro cobro.

**Efectivo no requiere MP ni túnel**, solo tasa configurada:

1. Médico crea estudio; administración emite presupuesto; paciente elige particular.
2. En Pago del estudio elegir efectivo, consultar importe y aceptar. Debe quedar pendiente y no habilitar extracción.
3. Entrar como administrador, abrir el mismo estudio y escribir el total recibido sin separador de miles. Un importe distinto no permite confirmar.
4. Confirmar el correcto: una operación, estudio habilitado y estado visible para el paciente.

**Mercado Pago**:

1. Repetir con otro estudio desde la URL pública. Elegir MP, aceptar importe y abrir el checkout.
2. Ingresar con el comprador de prueba y elegir tarjeta/cuotas disponibles. Aprobar.
3. Volver y actualizar estado si fuera necesario. Verificar ARS, cuotas, operación USD y habilitación. Actualizar otra vez no debe duplicar.
4. Probar rechazo: sigue pendiente. Cerrar pestaña y volver al estudio: conserva el intento.
5. Probar cobertura parcial y cupón; el descuento afecta solo el saldo del paciente. El cupón reservado no se reutiliza.
6. Probar reanálisis: no ofrece cupón y pasa a bioinformática al pagar.
7. Otra cuenta de paciente no puede leer ni pagar el estudio; médico y gerente no confirman efectivo.
8. Dos pestañas intentando pagar deben recuperar el mismo intento o recibir conflicto.

El simulador de webhook con ID ficticio no acredita estudios: se exige consultar un pago de prueba del proveedor asociado a la referencia.

## Endpoints y archivos

Contrato en /docs, etiqueta pagos. Prefijo /api/solicitudes-estudio/{id}/pagos:

| Método | Ruta | Función |
|---|---|---|
| POST | /cotizaciones | Guarda oferta; 201 |
| POST | /mercadopago o /efectivo | quote_id e Idempotency-Key; 200 |
| GET | raíz del prefijo | Lista intentos; 200 |
| POST | /{intento}/confirmar-efectivo | received_cents y rol administrativo; 200 |
| POST | /{intento}/conciliar | Consulta proveedores; 200 |
| POST | /{intento}/cerrar | Cierre seguro; 200 |

Estados pendientes en el cuerpo. Errores: 401 sin sesión/firma, 403 sin permiso, 404 inexistente, 409 conflicto, 422 entrada inválida y 503 proveedor/configuración no disponible.

- payment_checkout.py: cotización, reserva, efectivo y permisos.
- payment_reconciliation.py: evidencia externa, confirmación y cupones.
- mercadopago_client.py: HTTP y firma.
- PaymentPanel.jsx: selección y seguimiento.

Las pruebas automáticas usan bases temporales y transportes simulados; no consumen credenciales reales.

## Factura electrónica

Al confirmarse un pago con importe, se emite una Factura C en ARCA (Afip SDK, modo desarrollo, sin validez fiscal). Si ARCA falla, el pago sigue confirmado y la factura queda en `error`. Detalle en la [decisión 022](decisiones/022-facturacion-arca.md).

Configuración en **back/.env** (sin subir el token):

```dotenv
AFIP_ACCESS_TOKEN=
AFIP_ENVIRONMENT=dev
```

Sin token, o con otro entorno, no se factura. Si `AFIP_CUIT` y `AFIP_PUNTO_VENTA` no están en el `.env`, se usan el CUIT de prueba de Afip SDK y el punto de venta 1. No dejarlas vacías (`AFIP_CUIT=`): un valor vacío no es un número y el backend no arranca. Lo mismo con `AFIP_ENVIRONMENT=` vacío: no vale `dev` y no se factura.

Contrato en /docs, etiqueta facturas. Prefijo /api/solicitudes-estudio/{id}/factura:

| Método | Ruta | Función |
|---|---|---|
| GET | raíz del prefijo | Estado, número, CAE, vencimiento e importe; paciente dueño o administrativo |
| GET | /pdf | PDF de la factura emitida con la plantilla `invoice-c` de Afip SDK; mismos permisos. Si Afip SDK falla o la facturación no está configurada, devuelve un PDF simple |
| POST | /reintentar | Vuelve a emitir una factura en `error`; solo administrativo |

Los datos del emisor que imprime el PDF son de demo y se cambian con `INVOICE_ISSUER_NAME`, `INVOICE_ISSUER_ADDRESS`, `INVOICE_ISSUER_IVA_CONDITION`, `INVOICE_ISSUER_GROSS_INCOME` e `INVOICE_ISSUER_ACTIVITY_START`.

Errores: 401 sin sesión, 403 sin permiso, 404 estudio inexistente o sin factura, 409 factura no emitida (PDF) o que no está en `error` (reintento) y 503 facturación no configurada (solo en el reintento: ver la factura y su PDF funciona igual).

## Estudio pendiente sin botón de pago

Si aparece «Pendiente de pago» junto con «Todavía no se emitió el presupuesto», el registro no está listo para cobrar. El estudio mínimo de `seeders studies` puede tener esta combinación: su estado sirve para otras demos, pero carece del presupuesto necesario.

Para probar el circuito completo:

1. Ingresar como médico (`maria.gomez@exoma.test`) y crear una solicitud de estudio para Sofía Ramírez, seleccionando patologías o genes.
2. Como administración (`ana.torres@exoma.test`), abrir esa solicitud y elegir **Emitir presupuesto**.
3. Como paciente (`sofia.ramirez@exoma.test`), abrir el mismo estudio en **Mis estudios**, elegir **Pago particular** y **Confirmar modalidad**.
4. En **Pago del estudio**, elegir Mercado Pago y continuar con la cotización y el checkout.

Las cuentas nuevas del seed usan `Exoma2024!`; otras cuentas existentes conservan su contraseña. La preparación del seed está detallada en la [guía de datos](seed-datos-demo.md).

## Modalidad y dependencias externas

Emitir el presupuesto mantiene el estudio en `creado`. Al confirmar pago particular, pasa a `pendiente_pago`; elegir obra social lo lleva a `pendiente_autorizacion`.

La modalidad particular no requiere configurar obras sociales ni cupones. Esos clientes se inicializan únicamente cuando una operación los utiliza. Elegir una obra social sin configurar su servicio devuelve 503 y conserva el estado del estudio. Confirmar modalidad no realiza un cobro: el checkout de Mercado Pago se inicia después.

## Pagos de cuentas de prueba y live_mode

Mercado Pago puede devolver `live_mode: true` para operaciones de cuentas de prueba. En entorno `test`, la conciliación admite ese valor solo si `/users/me`, consultado con el token del backend, confirma el mismo vendedor y la etiqueta `test_user`. Se mantienen los controles de referencia, moneda e importe. Un error al verificar la cuenta no acredita el estudio.

Un intento anteriormente marcado `pago_no_coincide` puede recuperarse con **Actualizar estado**: se consulta nuevamente al proveedor y se registra el cobro una sola vez. No requiere un nuevo pago. Los intereses de las cuotas no se comparan con el presupuesto: se valida `transaction_amount`, el importe del estudio.
