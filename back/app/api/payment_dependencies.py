from fastapi import Depends
from app.config import get_settings
from app.api.dependencies import get_database_session
from app.api.study_dependencies import get_study_request_repository, get_study_notifier
from app.infrastructure.repositories.sqlalchemy_payment_repository import SqlAlchemyPaymentRepository
from app.infrastructure.external_services.mercadopago_client import MercadoPagoClient
from app.infrastructure.external_services.cupones_client import CuponesClient
from app.use_cases.payment_checkout import PaymentCheckout


def get_payment_checkout(session=Depends(get_database_session),studies=Depends(get_study_request_repository),notifier=Depends(get_study_notifier)):
    settings=get_settings()
    gateway=None
    if settings.mp_access_token and settings.mp_environment=='test' and settings.mp_collector_id:
        try:
            gateway=MercadoPagoClient(settings.mp_access_token.get_secret_value(),settings.payments_public_frontend_url,settings.payments_public_backend_url)
        except ValueError: pass
    coupons=CuponesClient(settings.cupones_api_key.get_secret_value(),settings.cupones_base_url) if settings.cupones_api_key else None
    return PaymentCheckout(SqlAlchemyPaymentRepository(session),studies,settings,gateway,coupons,notifier)
