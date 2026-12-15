"""Cotización y elección de medio. No se confía en importes enviados por el paciente."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from app.domain.entities.payment import PaymentConflict, convert_usd_cents, validate_rate
from app.domain.entities.budget import split_amounts
from app.domain.entities.roles import UserRole
from app.domain.entities.study import StudyStatus
from app.infrastructure.database.payment_models import PaymentQuoteModel, PaymentAttemptModel
from app.infrastructure.external_services.errors import ExternalServiceError
from app.use_cases.study_request_views import ensure_patient_owner
from app.use_cases.study_notifications import NoStudyNotifications
from app.use_cases.coupons import patient_ref

ADMIN_ROLES = (UserRole.LAB_ADMINISTRATOR, UserRole.SUPER_ADMIN)


def utc(value): return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def issue(attempt, code):
    attempt.issues = list(dict.fromkeys([*(attempt.issues or []), code]))


class PaymentCheckout:
    def __init__(self, repo, studies, settings, gateway=None, coupons=None, notifier=None, invoices=None):
        self.repo, self.studies, self.settings = repo, studies, settings
        self.gateway, self.coupons = gateway, coupons
        self.notifier = notifier or NoStudyNotifications()
        self.invoices = invoices

    def access(self, study_id, actor, patient_only=False):
        study = self.studies.get_study(study_id)
        if study is None: raise LookupError('El estudio no existe.')
        if patient_only or actor.role not in ADMIN_ROLES:
            ensure_patient_owner(self.studies, study, actor)
        return study

    def require_gateway(self):
        if self.gateway is None:
            raise ExternalServiceError('Mercado Pago', 'Mercado Pago no está configurado.', 503)
        return self.gateway

    def _amounts(self, study, code=None, reserved=False):
        if study.status != StudyStatus.PENDING_PAYMENT:
            raise PaymentConflict('El estudio no está pendiente de pago.')
        budget = self.studies.get_budget(study.id)
        if not budget or budget.patient_cents is None or budget.currency != 'USD':
            raise PaymentConflict('El presupuesto todavía no está listo para pagar.')
        coupon = self.studies.get_coupon(code) if code else None
        if code and (study.is_reanalysis or not coupon or coupon.patient_id != study.patient_id or
                     coupon.status not in (('paciente','canjeando') if reserved else ('paciente',))):
            raise ValueError('El cupón no está disponible para este estudio.')
        split = split_amounts(budget.total_cents, budget.coverage_percent or 0, coupon.percentage if coupon else 0)
        if split.patient_gross_cents != budget.patient_cents:
            raise PaymentConflict('El presupuesto cambió. Consultalo nuevamente.')
        return budget, split

    async def _verify_coupon(self, code, actor, percentage):
        if not code: return
        if self.coupons is None:
            raise ExternalServiceError('Cupones', 'El servicio de cupones no está configurado.', 503)
        offset = 0
        while True:
            result = await self.coupons.listar(limit=100,offset=offset)
            items = result['items']
            for item in items:
                if item.get('codigo') == code:
                    if (item.get('estado') != 'paciente' or item.get('paciente_id') != patient_ref(actor.id)
                        or Decimal(str(item.get('porcentaje_descuento'))) != Decimal(str(percentage))):
                        raise PaymentConflict('El cupón cambió o ya no está disponible.')
                    return
            offset += len(items)
            if not items or offset >= result.get('total', offset): break
        raise PaymentConflict('El cupón ya no está disponible.')

    async def quote(self, study_id, actor, method, coupon_code=None):
        if method not in ('efectivo','mercadopago'): raise ValueError('Medio de pago inválido.')
        study = self.access(study_id,actor,True)
        code = (coupon_code or '').strip() or None
        budget, split = self._amounts(study,code)
        if self.repo.active(budget.id): raise PaymentConflict('Ya hay un pago en curso. Revisalo antes de iniciar otro.')
        try: rate = validate_rate(self.settings.payments_usd_ars_rate)
        except (ValueError,TypeError):
            raise ExternalServiceError('Pagos','Falta configurar una cotización válida.',503) from None
        if method == 'mercadopago' and split.patient_cents: self.require_gateway()
        q = PaymentQuoteModel(study_id=study_id,budget_id=budget.id,patient_id=study.patient_id,method=method,
            total_usd_cents=budget.total_cents,coverage_percent=str(budget.coverage_percent or 0),
            net_usd_cents=split.patient_cents,discount_usd_cents=split.discount_cents,coupon_code=code,
            rate=str(rate),ars_cents=convert_usd_cents(split.patient_cents,rate),
            expires_at=datetime.now(UTC)+timedelta(minutes=self.settings.payments_quote_ttl_minutes))
        self.repo.add(q); self.repo.commit()
        return self.quote_view(q)

    async def start(self, study_id, actor, quote_id, method, key):
        self.access(study_id,actor,True)
        q = self.repo.quote(quote_id)
        if not q or q.study_id != study_id or q.method != method: raise LookupError('La cotización no existe.')
        if not key or len(key)>100: raise ValueError('Falta una clave de idempotencia válida.')
        existing = self.repo.by_key(actor.id,key) or self.repo.by_quote(q.id)
        if existing:
            if existing.quote_id != q.id or existing.method != method:
                raise PaymentConflict('La clave ya se usó para otra solicitud.')
            return self.attempt_view(existing)
        code = q.coupon_code
        if code:
            coupon = self.studies.get_coupon(code)
            self.repo.commit()  # no mantener transacción durante el HTTP
            await self._verify_coupon(code,actor,coupon.percentage if coupon else None)
        self.repo.lock_study(study_id)
        existing = self.repo.by_key(actor.id,key) or self.repo.by_quote(q.id)
        if existing:
            if existing.quote_id != q.id: raise PaymentConflict('La clave ya se usó para otra solicitud.')
            self.repo.commit(); return self.attempt_view(existing)
        study = self.access(study_id,actor,True)
        budget,split = self._amounts(study,code)
        if self.repo.active(budget.id): raise PaymentConflict('Ya hay un pago en curso para este estudio.')
        if utc(q.expires_at) <= datetime.now(UTC): raise PaymentConflict('La cotización venció. Solicitá una nueva.')
        if (q.budget_id,q.total_usd_cents,Decimal(q.coverage_percent),q.net_usd_cents,q.discount_usd_cents) != (
            budget.id,budget.total_cents,Decimal(str(budget.coverage_percent or 0)),split.patient_cents,split.discount_cents):
            raise PaymentConflict('El presupuesto cambió. Solicitá una nueva cotización.')
        if method == 'mercadopago' and q.ars_cents: self.require_gateway()
        if code and not self.studies.claim_coupon(code,study.patient_id): raise PaymentConflict('El cupón ya está reservado.')
        a = PaymentAttemptModel(quote_id=q.id,study_id=study_id,active_budget_id=budget.id,active_coupon_code=code,
            created_by=actor.id,request_key=key,method=method,status='creando' if method=='mercadopago' and q.ars_cents else 'pendiente',
            coupon_state='reservado' if code else 'sin_cupon')
        self.repo.add(a); self.repo.commit()
        if not q.ars_cents:
            from app.use_cases.payment_reconciliation import settle
            await settle(self,a.id,actor.id)
        elif method == 'mercadopago':
            try:
                preference = await self.gateway.create_preference(a.id,study_id,q.ars_cents)
            except ExternalServiceError:
                self.repo.lock_study(study_id); a=self.repo.attempt(a.id)
                a.status='requiere_revision'; issue(a,'creacion_incierta'); self.repo.commit()
                return self.attempt_view(a)
            self.repo.lock_study(study_id); a=self.repo.attempt(a.id)
            a.preference_id=preference['id']; a.checkout_url=preference['checkout_url']
            if not a.operation_id: a.status='pendiente'
            self.repo.commit()
        return self.attempt_view(self.repo.attempt(a.id))

    def get_attempt(self, study_id, actor, attempt_id):
        self.access(study_id,actor)
        a=self.repo.attempt(attempt_id)
        if not a or a.study_id!=study_id: raise LookupError('El pago no existe.')
        return a

    async def confirm_cash(self, study_id, actor, attempt_id, received_cents):
        if actor.role not in ADMIN_ROLES: raise PermissionError('Solo administración puede confirmar efectivo.')
        self.repo.lock_study(study_id)
        a=self.get_attempt(study_id,actor,attempt_id); q=self.repo.quote(a.quote_id)
        if a.method!='efectivo': raise PaymentConflict('Este pago no es en efectivo.')
        if type(received_cents) is not int or received_cents!=q.ars_cents:
            raise ValueError('El importe recibido debe coincidir con el total en ARS.')
        if a.status=='cerrado': raise PaymentConflict('La solicitud de efectivo fue cerrada.')
        self.repo.commit()
        from app.use_cases.payment_reconciliation import settle
        await settle(self,a.id,actor.id)
        return self.attempt_view(self.repo.attempt(a.id))

    async def close(self,study_id,actor,attempt_id):
        a=self.get_attempt(study_id,actor,attempt_id)
        if a.operation_id: raise PaymentConflict('Un pago confirmado no puede cerrarse sin cobro.')
        if a.status=='cerrado': return self.attempt_view(a)
        if a.method=='mercadopago':
            # No local cancel can guarantee absence of an in-flight transaction at MP.
            from app.use_cases.payment_reconciliation import reconcile
            await reconcile(self,a.id)
            a=self.repo.attempt(a.id)
            if a.operation_id: return self.attempt_view(a)
            if a.preference_id:
                await self.require_gateway().close_preference(a.preference_id)
            self.repo.lock_study(study_id); a=self.repo.attempt(a.id)
            if a.operation_id:
                self.repo.commit(); return self.attempt_view(a)
            issue(a,'cierre_mp_pendiente_verificacion'); a.status='requiere_revision'; self.repo.commit()
            return self.attempt_view(a)
        self.repo.lock_study(study_id); a=self.repo.attempt(a.id)
        if a.operation_id: raise PaymentConflict('El pago ya fue confirmado.')
        if a.coupon_state not in ('reservado','sin_cupon'):
            raise PaymentConflict('El cupón debe conciliarse antes de cerrar.')
        q=self.repo.quote(a.quote_id)
        if a.active_coupon_code: self.studies.release_coupon(a.active_coupon_code,q.patient_id)
        a.active_budget_id=None; a.active_coupon_code=None; a.status='cerrado'
        self.repo.commit(); return self.attempt_view(a)

    def list(self, study_id, actor):
        self.access(study_id,actor)
        return [self.attempt_view(a) for a in self.repo.attempts(study_id)]

    @staticmethod
    def quote_view(q):
        return {name:getattr(q,name) for name in ('id','method','net_usd_cents','discount_usd_cents','coupon_code','rate','ars_cents','expires_at')}

    def attempt_view(self,a):
        q=self.repo.quote(a.quote_id)
        return dict(id=a.id,method=a.method,status=a.status,quote=self.quote_view(q),
            checkout_url=a.checkout_url if a.status=='pendiente' and not a.operation_id and not a.preference_closed else None,
            issues=a.issues,confirmed_at=a.confirmed_at,coupon_state=a.coupon_state,
            payments=[dict(id=p.id,status=p.status,amount_cents=p.amount_cents,currency=p.currency,installments=p.installments,method=p.method) for p in self.repo.payments(a.id)])
