from sqlalchemy import Column, MetaData, Table, select

# Solo lo que usan las fases actuales; cada uno suma sus tablas.
TABLAS = ["provinces", "extraction_centers", "appointments", "extraction_notices", "samples",
          "studies", "study_pathologies", "audit_log"]


def copiar_a_staging(origen, destino):
    """Copia tal cual cada tabla a stg_<nombre>. Sin transformar nada."""
    fuente = MetaData()
    fuente.reflect(bind=origen, only=TABLAS)
    staging = MetaData()
    copias = {}
    for nombre in TABLAS:
        tabla = fuente.tables[nombre]
        # Mismas columnas pero sin claves foráneas: staging es una foto, no un modelo.
        copias[nombre] = Table(f"stg_{nombre}", staging, *[Column(c.name, c.type) for c in tabla.columns])
    staging.drop_all(destino)
    staging.create_all(destino)
    with origen.connect() as leer, destino.begin() as escribir:
        for nombre, copia in copias.items():
            filas = [dict(f) for f in leer.execute(select(fuente.tables[nombre])).mappings()]
            if filas:
                escribir.execute(copia.insert(), filas)
