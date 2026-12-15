# Exoma Care

**Sistema de gestión de estudios de exoma clínico**

Proyecto académico de Taller de Tecnologías de Producción de Software. Integra la gestión clínica, económica y logística de estudios genéticos, desde la ficha del paciente hasta la consulta de resultados. El diseño parte del relevamiento con el Product Owner, el glosario LEL y los escenarios del dominio.

## Funcionalidades

- Pacientes, historia clínica, validación de sospechas, dictado y antecedentes familiares con familiograma.
- Solicitudes de estudios, selección de genes, presupuestos y reanálisis.
- Cupones, cobertura de obra social, pagos con Mercado Pago o efectivo y facturación electrónica en modo desarrollo.
- Turnos de extracción, seguimiento de muestras, transporte, lotes, envíos e historial logístico.
- Registro de análisis bioinformáticos, consulta de resultados y notificaciones.
- Chatbot informativo para pacientes.

Las integraciones incluyen SNOMED, CDSS, Apigen, familiograma, GenLab, cupones, obras sociales, notificaciones, recorridos, FedEx, Mercado Pago y Afip SDK. Su disponibilidad requiere la configuración correspondiente; la autorización del Ministerio se simula y la facturación de desarrollo no tiene validez fiscal.

## Perfiles

Médico tratante, paciente, administrativo del laboratorio, bioinformático, gerente médico y superadministrador. El flujo de transporte utiliza actualmente el perfil administrativo.

## Tecnologías y arquitectura

| Área | Tecnologías |
| --- | --- |
| Frontend | React, Vite, React Router y Axios |
| Backend | Python, FastAPI, Uvicorn y Pydantic |
| Persistencia | SQLite, SQLAlchemy y migraciones Alembic |
| Autenticación | JWT y contraseñas con hash Argon2 |
| Integraciones y documentos | HTTPX, fpdf2, Leaflet y Afip SDK (`afip.py`) |
| Pruebas y calidad | pytest, Node Test Runner, happy-dom y Oxlint |

El frontend se organiza por funcionalidades. El backend separa rutas HTTP, casos de uso, dominio e infraestructura. Los repositorios acceden a la base de datos y los adaptadores conectan los servicios externos.

```text
React → API FastAPI → Casos de uso → Repositorios → SQLite
                                  → Adaptadores → APIs externas
```

## Puesta en marcha

1. Preparar el entorno virtual, instalar dependencias y configurar `back/.env` siguiendo la [guía del backend](back/README.md).
2. Desde `back`, ejecutar `python -m seeders` con el entorno virtual activado: aplica migraciones y carga los datos compartidos de demo. Las cuentas y escenarios están en la [guía del seed](docs/seed-datos-demo.md).
3. Iniciar el backend con `bash dev.sh` desde `back`.
4. En otra terminal, desde `front`, ejecutar `npm install` y `npm run dev`.

Los comandos de arranque corresponden a Git Bash. El frontend se sirve normalmente en [localhost:5173](http://localhost:5173); la API y su documentación Swagger están en [localhost:8000/docs](http://localhost:8000/docs).

Para actualizar solo el esquema, ejecutar `python -m alembic upgrade head` desde `back`, con el entorno virtual activado.

## Verificación

- Backend, desde `back` con el entorno virtual activado: `python -m pytest -q`.
- Frontend, desde `front`: `npm test`, `npm run lint` y `npm run build`.

## Documentación

- [Arquitectura](docs/arquitectura.md): capas, datos, integraciones y decisiones transversales.
- [Frontend](front/README.md) y [backend](back/README.md).
- [Datos y cuentas de demo](docs/seed-datos-demo.md).
- [Pacientes e historia clínica](docs/pacientes-clinica.md), [catálogo](docs/catalogo-patologias.md) e [integraciones clínicas](docs/integraciones-clinicas.md).
- [Pagos y facturación](docs/pagos.md), [logística](docs/logistica.md) y [chatbot](docs/chatbot.md).
- [Decisiones de implementación](docs/decisiones).

## Equipo

- Juan Manuel Sisti
- Ivo Neiman
- Camila Amilivia
- Tomas Capocasa

## Datos y configuración

Las demostraciones utilizan datos ficticios. Las credenciales se configuran en el entorno del backend a partir de `.env.example`; no se incluyen en Git. Tampoco se versionan bases locales, archivos sensibles, entornos virtuales ni dependencias instaladas.
