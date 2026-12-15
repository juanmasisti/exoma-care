# Datos del seed y demos

## Preparar la base

El seed carga cuentas y escenarios de desarrollo en la base configurada por `DATABASE_URL` (por defecto, `back/exoma_care.db`). No copia la base de otro integrante ni reinicia datos existentes. Las migraciones preparan la estructura; el seed agrega los datos.

Desde `back`, con el entorno virtual y `.env` preparados, ejecutar en Git Bash:

```bash
./.venv/Scripts/python.exe -m seeders
```

En PowerShell:

```powershell
.\.venv\Scripts\python.exe -m seeders
```

Sin argumentos equivale a `all`. Aplica las migraciones hasta `head` y ejecuta **users → patients → catalog → logistics → studies**.

Para una carga parcial, agregar su nombre:

| Opción | Datos |
| --- | --- |
| `users` | Seis cuentas iniciales. |
| `patients` | Ficha básica del paciente, vinculada a su cuenta previamente creada y dada de alta por la médica DEMO (`dra.maria.gomez`), que es quien accede a su historia clínica. |
| `catalog` | Cinco patologías con criterios SNOMED versionados. |
| `logistics` | Centros, feriados, turnos, muestras y lotes; requiere cuentas y paciente. |
| `studies` | Estudios del paciente en distintos estados. |
| `indicadores` | Seis meses de estudios, presupuestos, coberturas y pagos DEMO para los indicadores (pacientes con DNI 46000001 en adelante y tres médicos DEMO sin acceso). Después correr `python -m etl`. |
| `concepts` | Cuatro síntomas ficticios DEMO. Es opcional y **no se incluye en all**. |

Estas opciones aplican migraciones primero. `catalog-upgrade` es una operación separada.

## Cuentas de acceso

La contraseña inicial común es **`Exoma2024!`**. Iniciar sesión con el email.

| Perfil | Nombre | Email | Usuario |
| --- | --- | --- | --- |
| Médico tratante | María Gómez | `maria.gomez@exoma.test` | `dra.maria.gomez` |
| Administración del laboratorio | Ana Torres | `ana.torres@exoma.test` | `ana.torres` |
| Bioinformático | Lucas Fernández | `lucas.fernandez@exoma.test` | `lucas.fernandez` |
| Gerente médico | Carla Méndez | `carla.mendez@exoma.test` | `carla.mendez` |
| Superadministrador | Super Admin | `superadmin@exoma.test` | `superadmin.exoma` |
| Transportista | Pedro Álvarez | `pedro.alvarez@exoma.test` | `pedro.alvarez` |
| Paciente | Sofía Ramírez | `sofia.ramirez@exoma.test` | `paciente-45000001` |

Las contraseñas se guardan como hash. Son cuentas para desarrollo.

Al repetir `users`, las cuentas existentes conservan su contraseña, salvo el paciente DEMO: se restablece `Exoma2024!` si coinciden **rol, usuario, email y DNI**. Una coincidencia parcial no autoriza el restablecimiento.

```bash
./.venv/Scripts/python.exe -m seeders users
```

## Paciente y estudios

Sofía Ramírez tiene DNI `45000001` y nacimiento `1990-05-14`. Su ficha queda vinculada a su cuenta. Si ya existe por DNI, se conserva. El seed de pacientes no carga una sospecha clínica, síntomas ni resumen de historia clínica.

El seed de estudios prepara:

- Un estudio en cada estado `pagado`, `autorizado` y `pendiente_pago`, si el paciente no tiene ya uno en ese estado.
- Un estudio `en_area_bioinformatica` con genes `GAA` y `GBA`. Si existe uno en ese estado o en `en_analisis`, reutiliza el más reciente y agrega los genes faltantes.

Los primeros son registros mínimos para visualizar estados; no garantizan un circuito completo de solicitud, presupuesto y pago. Logística crea estudios adicionales.

**Para probar Mercado Pago**, crear una solicitud nueva con el médico, preparar el presupuesto desde administración y pagar como paciente. Ver la [guía de pagos](pagos.md). Los pagos simulados internos del seed no hacen cobros en Mercado Pago.

## Catálogo clínico

La carga utiliza [clinical_pathologies.json](../back/seeders/clinical_pathologies.json), una copia versionada de criterios de CDSS e identidades del catálogo base de Apigen. Incluye Fabry, Gaucher, Pompe, ASMD y mucopolisacaridosis tipo I, con cardinales, secundarios y códigos SNOMED.

**El seed no consulta estas APIs en vivo**. Todos parten del mismo archivo. La búsqueda de síntomas en SNOMED pertenece al funcionamiento de la aplicación.

`catalog` crea patologías faltantes y conserva las existentes, incluidas las personalizadas. No reemplaza automáticamente criterios previos.

### Actualizar criterios DEMO anteriores

Respaldar la base y actualizar sus migraciones. Luego inspeccionar:

```bash
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m seeders catalog-upgrade
```

La inspección no modifica datos. Informa `crear`, `actualizar_demo`, `sin_cambios`, `conservar_personalizada` o `conflicto_identidad`. Para aplicar las acciones compatibles:

```bash
./.venv/Scripts/python.exe -m seeders catalog-upgrade --apply
```

Esta opción exige una base existente y actualizada; no aplica migraciones automáticamente. Solo sustituye criterios DEMO que coincidan con la definición anterior conocida. Conserva personalizaciones e historial; no borra la base ni elimina automáticamente conceptos históricos.

## Logística

En una base nueva y con las dependencias preparadas:

| Datos | Escenario |
| --- | --- |
| 24 jurisdicciones y 100 centros | Centros ficticios distribuidos por capital, con nombres, direcciones y teléfonos DEMO. |
| Feriados | Nacionales fijos del año de ejecución y del siguiente. |
| 3 turnos reservados | Del paciente DEMO, a las 10:00; busca disponibilidad en los próximos 60 días. |
| 5 muestras | Listas para retiro. |
| 2 muestras | Recibidas. |
| 10 muestras | En un lote cerrado. |
| 9 muestras | En un lote en armado. |

Los escenarios de muestras buscan turnos desde 60 días antes de la ejecución. Fechas e identificadores pueden variar entre bases.

## Al volver a ejecutarlo

El seed evita duplicaciones por identidades y estados, pero **no restaura una foto exacta**:

- Conserva cuentas y ficha, salvo el restablecimiento del paciente DEMO descrito arriba.
- Conserva centros y agrega feriados faltantes.
- Completa hasta tres turnos actualmente reservados: si se consumieron, puede crear otros.
- Puede crear estudios de ejemplo si los anteriores cambiaron de estado.
- Reconoce grupos de muestras ya cargados por identificadores internos. Si un grupo quedó incompleto, lo informa para revisión. Un lote ya en armado puede impedir cargar otros grupos que necesitan uno.

No es necesario ejecutar `all` antes de cada prueba. Revisar la salida para saber qué creó, conservó u omitió.

## Recorrido de prueba

1. Ejecutar el seed completo para preparar la base.
2. Como gerente, revisar patologías y criterios.
3. Como médico, completar la ficha y crear una solicitud.
4. Como administración, preparar el presupuesto y probar logística o la confirmación de efectivo. Las órdenes del día las genera administración y el recorrido lo hace el transportista.
5. Como paciente, consultar la solicitud y probar el pago.
6. Como bioinformático, utilizar el estudio con `GAA` y `GBA`.
7. Como superadministrador, crear cuentas adicionales si se necesitan.

El seed no genera API keys, credenciales externas, tarjetas ni URLs de túneles. Las cuentas de Exoma Care son independientes de las cuentas compradora y vendedora de prueba de Mercado Pago.

## Referencias

El orden de carga está en [seeders/__main__.py](../back/seeders/__main__.py). Las implementaciones están en [users.py](../back/seeders/users.py), [patients.py](../back/seeders/patients.py), [clinical_catalog.py](../back/seeders/clinical_catalog.py), [logistics.py](../back/seeders/logistics.py) y [studies.py](../back/seeders/studies.py).

## Borrar datos de demo e ids

Desde la migración 0026, `users`, `patients`, `studies` y `samples` usan `AUTOINCREMENT` en SQLite: un id borrado no se vuelve a dar. Antes, borrar los últimos pacientes o estudios hacía que el siguiente repitiera el id, y como esos ids van en las claves de idempotencia de los avisos (`resultado-{id}-aviso`, `estudio-{id}-habilitado-...`), el servicio de notificaciones respondía 409 ("Idempotency-Key utilizada con otro contenido"). Si se borran filas en una base anterior a la 0026, conviene migrarla y llevar el contador por encima del id más alto que se haya usado: `UPDATE sqlite_sequence SET seq = 100 WHERE name IN ('patients', 'studies')`.
