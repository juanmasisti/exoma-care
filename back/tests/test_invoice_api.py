import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from test_invoices import billed, pay_cash
from test_payment_checkout import checkout
from test_study_request_repository import engine, session, repo, PATIENT, ADMIN, PHYSICIAN
from app.api.catalog_dependencies import get_current_user
from app.api.invoice_dependencies import get_invoice_patients, get_invoice_repository
from app.api.payment_dependencies import get_payment_checkout
from app.api.routes.invoices import router
from app.domain.entities.roles import UserRole
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.repositories.sqlalchemy_invoice_repository import SqlAlchemyInvoiceRepository
from app.infrastructure.repositories.sqlalchemy_patient_repository import SQLAlchemyPatientRepository


@pytest.fixture
def client(billed):
    service, study_id, issuer, session = billed
    app = FastAPI(); app.include_router(router)
    def actor(request: Request):
        users = {'patient': PATIENT, 'admin': ADMIN, 'physician': PHYSICIAN,
                 'other': AuthenticatedUser(41, 'other@test.test', UserRole.PATIENT)}
        if request.headers.get('user') not in users: raise HTTPException(401)
        return users[request.headers['user']]
    app.dependency_overrides[get_current_user] = actor
    app.dependency_overrides[get_payment_checkout] = lambda: service
    app.dependency_overrides[get_invoice_repository] = lambda: SqlAlchemyInvoiceRepository(session)
    app.dependency_overrides[get_invoice_patients] = lambda: SQLAlchemyPatientRepository(session)
    return TestClient(app), service, study_id, issuer, f'/api/solicitudes-estudio/{study_id}/factura'


def test_permissions_and_missing_invoice(client):
    c, service, study_id, issuer, url = client
    for path in ('', '/pdf'):
        assert c.get(url + path).status_code == 401
    assert c.post(url + '/reintentar').status_code == 401
    assert c.get(url, headers={'user': 'admin'}).json()['detail'] == 'El estudio todavía no tiene factura.'
    assert c.get('/api/solicitudes-estudio/999/factura', headers={'user': 'admin'}).status_code == 404
    pay_cash(service, study_id)
    for role in ('other', 'physician'):
        assert c.get(url, headers={'user': role}).status_code == 403
        assert c.get(url + '/pdf', headers={'user': role}).status_code == 403
    for role in ('patient', 'other', 'physician'):
        assert c.post(url + '/reintentar', headers={'user': role}).status_code == 403


def test_owner_sees_invoice_and_downloads_pdf(client):
    c, service, study_id, issuer, url = client
    pay_cash(service, study_id)
    invoice = c.get(url, headers={'user': 'patient'}).json()
    assert (invoice['status'], invoice['numero'], invoice['cae']) == ('emitida', 16739, '86481115343268')
    pdf = c.get(url + '/pdf', headers={'user': 'patient'})
    assert pdf.status_code == 200 and pdf.headers['content-type'] == 'application/pdf'
    assert pdf.content == b'%PDF-afip-sdk'
    assert c.post(url + '/reintentar', headers={'user': 'admin'}).status_code == 409


def test_pdf_falls_back_when_afip_sdk_fails(client):
    c, service, study_id, issuer, url = client
    pay_cash(service, study_id)
    issuer.pdf_bytes = None
    pdf = c.get(url + '/pdf', headers={'user': 'patient'})
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF') and pdf.content != b'%PDF-afip-sdk'


def test_pdf_falls_back_without_billing_configured(client):
    c, service, study_id, issuer, url = client
    pay_cash(service, study_id)
    service.invoices = None
    pdf = c.get(url + '/pdf', headers={'user': 'patient'})
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF') and pdf.content != b'%PDF-afip-sdk'


def test_admin_retries_failed_invoice(client):
    c, service, study_id, issuer, url = client
    issuer.fail = True
    pay_cash(service, study_id)
    assert c.get(url, headers={'user': 'patient'}).json()['status'] == 'error'
    assert c.get(url + '/pdf', headers={'user': 'patient'}).status_code == 409
    issuer.fail = False
    retried = c.post(url + '/reintentar', headers={'user': 'admin'})
    assert retried.status_code == 200 and retried.json()['status'] == 'emitida'
    assert len(issuer.sent) == 2


def test_failed_invoice_can_be_claimed_only_once(billed):
    service, study_id, issuer, session = billed
    issuer.fail = True
    pay_cash(service, study_id)
    invoices = SqlAlchemyInvoiceRepository(session)
    invoice_id = invoices.for_study(study_id).id
    assert invoices.claim_retry(invoice_id) is True
    assert invoices.claim_retry(invoice_id) is False


def test_retry_without_billing_configured(client):
    c, service, study_id, issuer, url = client
    issuer.fail = True
    pay_cash(service, study_id)
    service.invoices = None
    assert c.post(url + '/reintentar', headers={'user': 'admin'}).status_code == 503
