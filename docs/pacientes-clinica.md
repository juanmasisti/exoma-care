# Pacientes e información clínica: EC-07

Implementación y reglas: [decisión 004](decisiones/004-pacientes-clinica.md).
Requiere JWT con rol `treating_physician`. Cada médico consulta y edita las fichas que creó y las que el paciente le compartió (más las sin creador registrado); sin acceso, 404. El paciente administra los accesos desde «Mis médicos» ([decisión 025](decisiones/025-acceso-medicos-historia-clinica.md)).

| Método y ruta | Función |
| --- | --- |
| GET /api/patients?q=&limit=20&offset=0 | Búsqueda por nombre, apellido o DNI; paginación |
| POST /api/patients/validate | Comprueba el formulario sin guardar |
| POST /api/patients | Alta clínica, devuelve 201 |
| GET /api/patients/{id} | Ficha actual y evidencia de la revisión |
| PUT /api/patients/{id} | Reemplaza ficha completa y exige `version` |
| GET /api/patients/{id}/history | Revisiones, autor y evidencia guardada |

Formulario: `dni`, `first_name`, `last_name`, `birth_date` (AAAA-MM-DD), `phone`, `email`, `clinical_summary`, `suspicion_type` (`clinical` o `family`), `family_history`, `pathology_ids` y `symptom_ids`. Los IDs deben existir en el catálogo. No acepta campos adicionales. Ver esquemas y ejemplos interactivos en `/docs` del backend.

Errores: 401 sin sesión, 403 rol no autorizado, 404 paciente inexistente, 409 DNI duplicado o versión antigua, 422 datos o criterios inválidos. La validación devuelve un resultado por sospecha; guardar exige que todos sean válidos. El alta crea la cuenta del paciente y le envía la contraseña temporal por correo antes de confirmar: paciente, cuenta, estudio inicial y correo van juntos. Si el correo falla responde 503 y no queda nada guardado, así que el alta se puede reintentar con el mismo DNI y email. La clave de idempotencia del correo es única por alta (`patient-{id}-initial-credentials-{token}`), porque SQLite reutiliza el id de un paciente borrado y el servicio de avisos rechaza con 409 una clave repetida.

### Solicitud de estudio inicial

Solo en el alta (`POST`), el cuerpo puede traer `initial_study` para crear también la solicitud de estudio de la primera consulta:

```json
"initial_study": {
  "pathology_codes": ["FABRY"],
  "additional_genes": ["NOTCH3"],
  "include_secondary_findings": false
}
```

`pathology_codes` son códigos de Apigen (de 1 a 20), `additional_genes` admite hasta 200 símbolos y `include_secondary_findings` vale `false` por defecto. La respuesta agrega `initial_study_id`: el id del estudio creado, en estado `creado`, o `null` si no se pidió. Sin `initial_study`, el alta funciona igual que antes.

Primero se valida la ficha y se consultan las patologías y genes en Apigen. Recién después se guardan el paciente, su cuenta y el estudio, en una sola transacción. Si algo falla (patología o gen desconocido, Apigen caído, DNI duplicado, correo de credenciales), no queda nada guardado: responde 422, 503/502 o 409, según el caso. `PUT` rechaza `initial_study` con 422.

En el formulario, la sección "Solicitud de estudio inicial" viene marcada por defecto. Sus patologías no se eligen de nuevo: son las sospechas de la sección 2 cuyo `apigen_code` existe en el catálogo de Apigen. Solo se agregan genes adicionales y, si corresponde, hallazgos secundarios. Si una sospecha no tiene `apigen_code` válido, se avisa que no suma genes. El alta sin solicitud inicial no necesita que Apigen esté configurado. Desde la ficha, **Solicitar estudio** abre la nueva solicitud con el paciente precargado (`/estudios/nuevo?paciente=ID`).

## Preparar y ejecutar (Git Bash)

Con entorno y `back/.env` preparados, desde `back`:

```bash
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m alembic current
# Comparar la revisión con `python -m alembic heads`. Carga opcional del catálogo:
./.venv/Scripts/python.exe -m seeders catalog
bash dev.sh
```

El cargador no crea usuarios. Las instrucciones generales están en el README del backend. Antes de migrar una base con información que se quiera conservar, realizar un respaldo. El downgrade a 0002 se detiene si existen pacientes sin cuenta, para evitar imponer cuentas ficticias.

En otra terminal, desde `front`: `npm install` la primera vez y `npm run dev` para iniciar. Ingresar como médico abre `/medico/pacientes`; el catálogo sigue disponible en la navegación. Gerente conserva su módulo de catálogo.

## Verificación

Backend: `./.venv/Scripts/python.exe -m pytest -q` desde `back`.
Frontend: `npm test`, `npm run lint` y `npm run build` desde `front`.
Los tests usan datos ficticios y bases temporales; no requieren cargar pacientes en la base local.

## Ampliación EC-08

La familia opcional tiene versión e historial independientes. Ver [información familiar](informacion-familiar.md). Las revisiones `0003` y `0005` documentan el origen de estos módulos. Para preparar el sistema completo, usar la cabeza actual indicada por `alembic heads`.
