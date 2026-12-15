from fastapi import FastAPI

from app.api.routes.admin_users import router as admin_users_router
from app.api.routes.appointments import router as appointment_router
from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.bioinformatics import router as bioinformatics_router
from app.api.routes.chatbot import router as chatbot_router
from app.api.routes.terminology import router as terminology_router
from app.api.routes.clinical_integrations import router as clinical_integrations_router
from app.api.routes.familiogram import router as familiogram_router
from app.api.routes.coupons import router as coupon_router
from app.api.routes.demo import router as demo_router

from app.api.routes.extraction import router as extraction_router
from app.api.routes.extraction_centers import router as extraction_center_router
from app.api.routes.family import router as family_router
from app.api.routes.patient_physicians import router as patient_physicians_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.patients import router as patient_router
from app.api.routes.sample_sets import router as sample_set_router
from app.api.routes.pathologies import router as pathology_router
from app.api.routes.shipments import router as shipment_router
from app.api.routes.studies import router as study_router
from app.api.routes.study_requests import router as study_request_router
from app.api.routes.transport import router as transport_router

from app.api.routes.payments import router as payment_router
from app.api.routes.payment_webhooks import router as payment_webhook_router
from app.api.routes.invoices import router as invoice_router
from app.api.routes.indicators import router as indicators_router
from app.api.routes.indicators_clinica import router as indicators_clinica_router
from app.api.routes.indicators_actualizar import router as indicators_actualizar_router
from app.api.routes.indicators_estudios import router as indicators_estudios_router
from app.api.routes.indicators_logistica import router as indicators_logistica_router

app = FastAPI(title="EXOMA CARE API")

app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(pathology_router)
app.include_router(patient_router)
app.include_router(family_router)
app.include_router(patient_physicians_router)
app.include_router(extraction_center_router)
app.include_router(study_router)
app.include_router(study_request_router)
app.include_router(coupon_router)
app.include_router(bioinformatics_router)
app.include_router(notifications_router)
app.include_router(chatbot_router)
app.include_router(appointment_router)
app.include_router(audit_router)
app.include_router(transport_router)
app.include_router(sample_set_router)
app.include_router(shipment_router)
app.include_router(extraction_router)

app.include_router(terminology_router)
app.include_router(clinical_integrations_router)
app.include_router(familiogram_router)
app.include_router(demo_router)

app.include_router(payment_router)
app.include_router(payment_webhook_router)
app.include_router(invoice_router)
app.include_router(indicators_router)
app.include_router(indicators_estudios_router)
app.include_router(indicators_clinica_router)
app.include_router(indicators_logistica_router)
app.include_router(indicators_actualizar_router)
