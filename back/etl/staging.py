from sqlalchemy import Column, MetaData, Table, select

# Solo lo que usan las fases actuales; cada uno suma sus tablas.
TABLAS = ["provinces", "extraction_centers", "appointments", "extraction_notices", "samples",
          "patients", "users", "studies", "study_pathologies",
          # Estudios y pagos (Tomás).
          "study_budgets", "coverage_requests", "financial_operations", "coupons", "payment_quotes",
          "payment_attempts", "provider_payments", "invoices", "audit_log",
          # Logística (pregunta 5): historial de las muestras.
          "sample_events"]

# Lista explícita: agregar columnas operativas no debe copiar credenciales o historias.
# La fecha de nacimiento se necesita para calcular la edad a la fecha de la solicitud (Juanma) y si un Pompe
# es urgente (Camila); permanece únicamente en staging, no en dimensiones ni hechos.
COLUMNAS = {
    "patients": ("id", "fecha_nacimiento"),
    "users": ("id", "specialty"),
    "studies": ("id", "patient_id", "physician_id", "created_at", "status", "original_study_id",
                "resultado_diagnostico"),
    "study_pathologies": ("study_id", "code", "name"),
    # Estudios y pagos (Tomás): sin URLs de simulación, links de pago ni datos de la factura.
    "study_budgets": ("id", "study_id", "total_cents", "issued_at", "payment_mode", "insurer_external_id",
                      "insurer_name", "coverage_percent", "insurer_cents", "patient_cents", "discount_cents"),
    "coverage_requests": ("id", "study_id", "insurer_external_id", "status", "created_at", "resolved_at"),
    "financial_operations": ("id", "study_id", "type", "status", "amount_cents", "discount_cents",
                             "coupon_code", "method", "created_at"),
    "coupons": ("code", "medico_id"),
    "payment_quotes": ("id", "ars_cents"),
    "payment_attempts": ("id", "quote_id", "operation_id"),
    "provider_payments": ("attempt_id", "status", "installments"),
    "invoices": ("operation_id", "status"),
    # Del historial solo hacen falta los cambios de los estudios (el filtro de filas va en el transform).
    "audit_log": ("id", "at", "entity", "entity_id", "changes"),
    "sample_events": ("id", "sample_id", "to_status", "at"),
}


def copiar_a_staging(origen, destino):
    """Copia las columnas necesarias sin modificar valores ni crear FK."""
    fuente = MetaData()
    fuente.reflect(bind=origen, only=TABLAS, resolve_fks=False)
    staging = MetaData()
    copias, columnas = {}, {}
    for nombre in TABLAS:
        tabla = fuente.tables[nombre]
        columnas[nombre] = [tabla.c[c] for c in COLUMNAS[nombre]] if nombre in COLUMNAS else list(tabla.columns)
        copias[nombre] = Table(f"stg_{nombre}", staging,
                              *[Column(c.name, c.type) for c in columnas[nombre]])
    staging.drop_all(destino)
    staging.create_all(destino)
    with origen.connect() as leer, destino.begin() as escribir:
        for nombre, copia in copias.items():
            filas = [dict(f) for f in leer.execute(select(*columnas[nombre])).mappings()]
            if filas:
                escribir.execute(copia.insert(), filas)
