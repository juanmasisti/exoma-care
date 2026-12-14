from sqlalchemy import Column, MetaData, Table, select

# Solo lo que usan las fases actuales; cada uno suma sus tablas.
TABLAS = ["provinces", "extraction_centers", "appointments", "extraction_notices", "samples",
          "patients", "studies", "study_pathologies", "audit_log"]

# Lista explícita: agregar columnas operativas no debe copiar credenciales o historias.
# La fecha de nacimiento se necesita para saber si un Pompe es urgente (menor de 4 meses);
# permanece únicamente en staging, no en dimensiones ni hechos.
COLUMNAS = {
    "patients": ("id", "fecha_nacimiento"),
    "studies": ("id", "patient_id", "created_at", "status", "original_study_id", "resultado_diagnostico"),
    "study_pathologies": ("study_id", "code", "name"),
    "audit_log": ("id", "at", "entity", "entity_id", "changes"),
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
