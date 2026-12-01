"""Confirmación única y conciliación con evidencia del proveedor."""
import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from app.domain.entities.payment import PaymentConflict
from app.domain.entities.study import StudyStatus
from app.domain.entities.study_request import status_after_patient_payment
from app.infrastructure.database.payment_models import ProviderPaymentModel
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.payment_checkout import issue
from app.use_cases.coupons import patient_ref
from app.use_cases.study_notifications import notify

logger = logging.getLogger(__name__)


async def recover_coupon(service, attempt_id):
    """Read-only recovery of the coupon reserved by this attempt; never repeat a canje."""
    repo=service.repo; a=repo.attempt(attempt_id); q=repo.quote(a.quote_id)
    repo.commit()
    offset=0
    try:
        while True:
            page=await service.coupons.listar(limit=100,offset=offset)
            rows=page['items']
            for row in rows:
                if row.get('codigo')!=q.coupon_code: continue
                if row.get('estado')!='usado' or row.get('paciente_id')!=patient_ref(a.created_by): return False
                repo.lock_study(a.study_id); a=repo.attempt(attempt_id)
                if a.coupon_state=='confirmado': repo.commit(); return True
                if a.active_coupon_code!=q.coupon_code:
                    repo.commit(); return False
                a.coupon_state='confirmado'; a.active_coupon_code=None
                a.issues=[i for i in a.issues if i!='cupon_pendiente_conciliacion']
                service.studies.mark_coupon_used(q.coupon_code,a.study_id)
                repo.commit(); return True
            offset+=len(rows)
            if not rows or offset>=page.get('total',offset): return False
    except ExternalServiceError:
        return False


async def redeem_coupon(service, attempt_id):
    repo=service.repo
    a=repo.attempt(attempt_id); q=repo.quote(a.quote_id)
    if not q.coupon_code or a.coupon_state=='confirmado': return True
    if service.coupons is None:
        issue(a,'cupon_pendiente_conciliacion'); repo.commit(); return False
    repo.lock_study(a.study_id); a=repo.attempt(attempt_id)
    if a.coupon_state=='confirmado': repo.commit(); return True
    if a.coupon_state!='reservado':
        # Recover by reading the provider, never by repeating the write.
        repo.commit(); return await recover_coupon(service,attempt_id)
    a.coupon_state='canjeando'; repo.commit()
    try:
        await service.coupons.canjear(patient_ref(a.created_by),q.coupon_code)
    except ExternalServiceError:
        repo.lock_study(a.study_id); a=repo.attempt(attempt_id)
        a.coupon_state='incierto'; issue(a,'cupon_pendiente_conciliacion'); repo.commit(); return False
    repo.lock_study(a.study_id); a=repo.attempt(attempt_id)
    a.coupon_state='confirmado'; a.active_coupon_code=None
    a.issues=[i for i in a.issues if i!='cupon_pendiente_conciliacion']
    service.studies.mark_coupon_used(q.coupon_code,a.study_id)
    repo.commit(); return True


async def settle(service, attempt_id, actor_id=None):
    repo=service.repo; a=repo.attempt(attempt_id); q=repo.quote(a.quote_id)
    if not q.ars_cents and q.coupon_code and not await redeem_coupon(service,attempt_id):
        return
    repo.lock_study(a.study_id); a=repo.attempt(attempt_id)
    if a.operation_id:
        repo.commit()
        await redeem_coupon(service,attempt_id)
        return
    if a.status=='cerrado': raise PaymentConflict('El intento fue cerrado.')
    # Recheck evidence under the same lock used by provider updates.
    if a.method=='mercadopago' and q.ars_cents:
        approved=[p for p in repo.payments(a.id) if p.status=='approved'
                  and p.currency=='ARS' and p.amount_cents==q.ars_cents]
        if not approved:
            a.status='requiere_revision'; repo.commit(); return
    study=service.studies.get_study(a.study_id)
    if study.status!=StudyStatus.PENDING_PAYMENT:
        issue(a,'estado_estudio_incompatible'); a.status='requiere_revision'; repo.commit(); return
    budget=service.studies.get_budget(a.study_id)
    if (budget.id,budget.total_cents,Decimal(str(budget.coverage_percent or 0))) != (
            q.budget_id,q.total_usd_cents,Decimal(q.coverage_percent)):
        issue(a,'presupuesto_modificado'); a.status='requiere_revision'; repo.commit(); return
    operation_id=service.studies.register_operation(study_id=a.study_id,budget_id=q.budget_id,patient_id=q.patient_id,
        op_type='cobro_paciente',status='registrada',amount_cents=q.net_usd_cents,currency='USD',
        discount_cents=q.discount_usd_cents,coupon_code=q.coupon_code,
        method=a.method if q.ars_cents else 'sin_cargo',created_by_user_id=actor_id or a.created_by)
    if not service.studies.transition_status(study.id,StudyStatus.PENDING_PAYMENT,
            status_after_patient_payment(budget.payment_mode,reanalysis=study.is_reanalysis)):
        repo.rollback(); raise PaymentConflict('El estudio cambió de estado.')
    a.operation_id=operation_id; a.confirmed_by=actor_id; a.confirmed_at=datetime.now(UTC)
    a.status='confirmado'; a.active_budget_id=None; a.checkout_url=None
    repo.commit()
    await redeem_coupon(service,attempt_id)
    await notify(service.notifier.estudio_habilitado,service.studies.get_study(study.id))

    if service.invoices is not None:
        # La factura es best effort, como el aviso: si algo falla, el pago ya confirmado no se rompe.
        try:
            await service.invoices.por_pago(study_id=a.study_id, patient_id=q.patient_id,
            operation_id=operation_id, ars_cents=q.ars_cents, pagado_el=a.confirmed_at)
        except Exception:  # noqa: BLE001
            repo.rollback()
            logger.exception("Falló la factura del estudio %s.", a.study_id)


def payment_cents(payment):
    try:
        amount=Decimal(str(payment['transaction_amount']))*100
        if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value(): raise ValueError()
        return int(amount)
    except (KeyError,InvalidOperation,ValueError) as exc:
        raise ExternalServiceError('Mercado Pago','El proveedor devolvió un importe inválido.',502) from exc


async def apply_payment(service, payment):
    repo=service.repo
    reference=payment.get('external_reference')
    a=repo.attempt(reference) if isinstance(reference,str) else None
    if not a: return None
    repo.lock_study(a.study_id); a=repo.attempt(a.id); q=repo.quote(a.quote_id)
    if a.method!='mercadopago': repo.rollback(); return None
    valid=(payment.get('currency_id')=='ARS' and payment_cents(payment)==q.ars_cents
        and str(payment.get('collector_id'))==str(service.settings.mp_collector_id)
        )
    if valid and payment.get('live_mode') is not False:
        valid = (payment.get('live_mode') is True
                 and service.settings.mp_environment == 'test'
                 and await service.gateway.is_test_collector(payment.get('collector_id')))
    if not valid:
        id=str(payment['id'])
        row=repo.session.get(ProviderPaymentModel,id)
        if row and row.attempt_id!=a.id: raise PaymentConflict('El pago pertenece a otro intento.')
        if row is None:
            repo.add(ProviderPaymentModel(id=id,attempt_id=a.id,status='no_coincide',
                status_detail=str(payment.get('status') or '')[:120],amount_cents=payment_cents(payment),
                currency=str(payment.get('currency_id') or '')[:3]))
        issue(a,'pago_no_coincide');
        if not a.operation_id: a.status='requiere_revision'
        repo.commit(); return a.id
    id=str(payment['id'])
    old=repo.session.get(ProviderPaymentModel,id)
    if old and old.attempt_id!=a.id: raise PaymentConflict('El pago pertenece a otro intento.')
    status=payment.get('status','unknown')
    # Do not roll back an approved/refunded payment because of a delayed older event.
    if old and old.status in ('refunded','charged_back') and status not in ('refunded','charged_back'):
        repo.commit(); return a.id
    if old and old.status=='approved' and status in ('pending','in_process','rejected','authorized','cancelled'):
        status=old.status
    row=old or ProviderPaymentModel(id=id,attempt_id=a.id)
    row.status=status; row.status_detail=str(payment.get('status_detail') or '')[:120]
    row.amount_cents=payment_cents(payment); row.currency='ARS'
    row.installments=payment.get('installments'); row.method=payment.get('payment_method_id')
    row.updated_at=datetime.now(UTC); repo.add(row)
    if not any(p.status == 'no_coincide' for p in repo.payments(a.id)):
        a.issues = [i for i in a.issues if i != 'pago_no_coincide']
    approved=[p for p in repo.payments(a.id) if p.status=='approved']
    if status in ('refunded','charged_back'):
        issue(a,'reembolso_o_contracargo')
        if not a.operation_id: a.status='requiere_revision'
    if len(approved)>1: issue(a,'cobro_duplicado')
    repo.commit()
    if status=='approved' and a.status!='cerrado': await settle(service,a.id)
    elif status=='approved':
        issue(a,'cobro_posterior_al_cierre'); repo.commit()
    return a.id


async def reconcile(service, attempt_id, payment=None):
    a=service.repo.attempt(attempt_id)
    q=service.repo.quote(a.quote_id)
    if not q.ars_cents and a.status!='cerrado':
        await settle(service,a.id)
        return service.attempt_view(service.repo.attempt(a.id))
    if a.method!='mercadopago':
        if a.operation_id: await redeem_coupon(service,a.id)
        return service.attempt_view(service.repo.attempt(a.id))
    gateway=service.require_gateway()
    if payment is not None:
        await apply_payment(service,payment)
    else:
        service.repo.commit()
        payments=await gateway.find_payments(a.id)
        for item in payments:
            full=await gateway.get_payment(str(item['id']))
            if full.get('external_reference')!=a.id: continue
            await apply_payment(service,full)
    a=service.repo.attempt(attempt_id)
    if not a.preference_id and a.status!='cerrado':
        service.repo.commit()
        recovered=await gateway.find_preference(a.id)
        if recovered:
            service.repo.lock_study(a.study_id); a=service.repo.attempt(attempt_id)
            a.preference_id=recovered['id']; a.checkout_url=recovered['checkout_url']
            a.issues=[i for i in a.issues if i!='creacion_incierta']
            if not a.operation_id and not a.issues: a.status='pendiente'
            service.repo.commit()
    if a.operation_id:
        await redeem_coupon(service,a.id)
        if a.preference_id and not a.preference_closed:
            service.repo.commit()
            try:
                await gateway.close_preference(a.preference_id)
            except ExternalServiceError:
                issue(a,'cierre_preferencia_pendiente')
            else:
                a.preference_closed=True
                a.issues=[i for i in a.issues if i!='cierre_preferencia_pendiente']
            service.repo.commit()
    return service.attempt_view(service.repo.attempt(a.id))
