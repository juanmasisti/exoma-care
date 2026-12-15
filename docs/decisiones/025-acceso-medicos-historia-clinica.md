# Acceso de médicos a la historia clínica

Fecha: 15/12/2026. Reemplaza el permiso global entre médicos de las decisiones
[004](004-pacientes-clinica.md) y [005](005-informacion-familiar.md).

## Contexto

Un paciente puede cambiar de médico. El paciente puede darle permiso a otro médico de la institución, que no
es el que lo dio de alta, para ver su historia clínica. Con el permiso global anterior (todos los médicos
veían y editaban todas las fichas) ese permiso no tenía efecto.

## Decisión

- **Quién accede a la ficha** (datos, historia, familia y familiograma): el médico que dio de alta al paciente
  (`patients.created_by_physician_id`) y los médicos a los que el paciente les dio acceso.
- El médico con acceso **ve y edita igual que el creador** y puede pedir estudios para ese paciente.
- **Pacientes sin creador registrado** (cargados antes de guardar quién los dio de alta) siguen visibles para
  todos los médicos mientras el paciente no elija ninguno («Mis médicos» los muestra como «Puede acceder» y lo
  avisa). Cuando da acceso a uno, solo acceden los elegidos; si después los quita a todos, vuelve a quedar abierta.
- **Sin acceso → 404** con el mismo mensaje que un paciente inexistente: no revela si la ficha existe.
- Tabla `patient_physician_access (patient_id, physician_id, granted_at)`, migración `0029`, con CASCADE al
  borrar el paciente. La regla vive en un solo lugar: `SQLAlchemyPatientRepository.access_condition`; la usan
  el listado y la ficha (filtro existente `physician_scope`), la dependencia `patient_access` de familia y
  familiograma, el alta de solicitudes de estudio y la asignación de un cupón a un paciente.
- **El paciente administra los accesos** en «Mis médicos» (`/paciente/medicos`):
  - `GET /api/paciente/medicos`: médicos tratantes de la institución con `access` = `creator`, `granted`, `none`
    u `open` (ficha sin creador y sin médicos elegidos).
  - `PUT /api/paciente/medicos/{id}`: da acceso (204, idempotente; 404 si no es médico tratante).
  - `DELETE /api/paciente/medicos/{id}`: quita el acceso (204). Al creador no se le puede quitar (409).
- El seed deja al paciente DEMO dado de alta por la médica DEMO (en una base ya sembrada lo completa si faltaba).

## Qué no cambia

Estudios y resultados siguen limitados al médico que los pidió. La validación de DNI y correo duplicados sigue
siendo global. El alta de paciente registra al médico que la hace como creador.

## Pruebas

`back/tests/test_patient_api.py`, `test_family_api.py`, `test_study_request_use_cases.py`, `test_migrations.py`;
`front/tests/paciente-medicos.test.mjs`.
