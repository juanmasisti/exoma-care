# Remuestreo por falta de calidad

Fecha: 15/12/2026. Reemplaza la regla de volumen mínimo de la [decisión 011](011-extraccion-y-remuestreo.md).

## Contexto

Cambió el requerimiento: el volumen extraído ya no decide si la muestra sirve. En su lugar, cuando el
laboratorio detecta que la muestra no tiene la calidad necesaria, se pide un remuestreo. La comunicación
entre el laboratorio y el administrativo es externa al sistema.

## Decisión

- **Sin mínimo de volumen.** Toda muestra que avisa el bot nace `ready_for_pickup` y vigente; el estudio pasa
  a `listo_para_retirar`. El volumen se sigue guardando. Se eliminaron `MIN_SAMPLE_VOLUME_ML` y
  `sample_is_usable`; `initial_sample_status` devuelve siempre `ready_for_pickup`.
- **Lo pide el administrativo** desde **Estados de Estudios**, con un motivo obligatorio (1 a 500 caracteres):
  `POST /api/solicitudes-estudio/{id}/muestras/remuestreo` `{"motivo": "..."}`, rol `lab_administrator`.
  No va en el simulador del bot, que representa un sistema externo.
- Reusa `ExtractionService.solicitar_remuestreo`: en una transacción descarta la muestra vigente (evento con
  actor y motivo), el estudio vuelve a `requiere_remuestreo` y después se avisa por mail al paciente y al
  médico (decisión 014). El paciente saca un turno nuevo **sin volver a pagar**; es el mismo estudio.
- **Desde qué estado de la muestra:** `ready_for_pickup` o `received` (`QUALITY_RESAMPLE_STATUSES`). Con el
  transportista, **en un lote** o ya en viaje al laboratorio de secuenciación (salió en un lote) no se permite
  (409): sacarla del lote dejaría un lugar libre y no hace falta.
- Un estudio con **resultado disponible** no se remuestrea (409).
- Errores: 404 sin muestra vigente (también un segundo pedido seguido), 409 estado no permitido o la muestra
  cambió a la vez, 422 motivo inválido, 403 otro rol.

## Qué no cambia

El cambio manual de estado de la muestra, pagos, turnos, lotes y el seguimiento del paciente (que ya muestra
«Hay que repetir la extracción» con el motivo). Las muestras viejas descartadas por volumen conservan su
historial; en el seguimiento se explican con un texto genérico, y si el bot repite uno de esos avisos se responde
el estado con el que nació la muestra (su primer evento), como la primera vez.

## Pruebas

`back/tests/test_extraction_api.py`, `test_logistics_domain.py`, `test_demo_extraction_api.py`;
`front/tests/estados-estudios.test.mjs`, `simulador-bot.test.mjs`, `turnos-seguimiento.test.mjs`.
