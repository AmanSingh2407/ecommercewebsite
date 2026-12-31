import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from queue import Queue
from secrets import token_urlsafe
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, connection, connections, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from inventory.models import Inventory, StockMovement, StockReservation
from inventory.services import release_reservation
from orders.models import Order, VendorSubOrder
from payments import marketplace_services, webhooks
from payments.gateways.base import GatewayOrder, GatewayPayment
from payments.gateways.exceptions import GatewayError
from payments.gateways.razorpay import RazorpayGateway
from payments.models import Payment, PaymentWebhookEvent
from payments.services import PaymentError
from payments.tests_marketplace_initiation_expiry import MarketplacePaymentInitiationExpiryTests, _MockGateway
from vendors.tests_kyc_api import authenticated

URL = '/api/v1/payments/webhooks/razorpay/'
VERIFY = '/api/v1/payments/marketplace/{}/verify/'
ACCOUNT = 'acc_Phase4HSynthetic'

@override_settings(
    RAZORPAY_ACCOUNT_ID=ACCOUNT,
    RAZORPAY_WEBHOOK_SECRET=token_urlsafe(36),
    RAZORPAY_PREVIOUS_WEBHOOK_SECRET=token_urlsafe(36),
    PAYMENTS_WEBHOOK_MAX_TRIES=2,
)
class MarketplaceWebhookTests(MarketplacePaymentInitiationExpiryTests):
    def payment(self, short_deadline=False, *, hold_only=False):
        self.buyer, self.api, self.order, self.hold = self._create_online_order('webhook')
        if short_deadline:
            deadline = timezone.now()+timedelta(seconds=6)
            if not hold_only:
                Order.objects.filter(pk=self.order.pk).update(payment_expires_at=deadline)
            StockReservation.objects.filter(pk=self.hold.pk).update(expires_at=deadline)
            self.order.refresh_from_db()
            self.hold.refresh_from_db()
        gw = _MockGateway()
        with patch('payments.marketplace_services.get_gateway', return_value=gw):
            marketplace_services.initiate_marketplace_online_payment(order_id=self.order.pk, actor=self.buyer)
        self.pay = Payment.objects.get(order=self.order)
        self.pid = 'pay_Phase4HPrimary'
        self.remote = GatewayOrder(self.pay.gateway_order_id, 54900, 'INR', self.pay.gateway_receipt, 'PAID', 54900, 0)
        self.observed = GatewayPayment(self.pid, self.pay.gateway_order_id, 54900, 'INR', 'CAPTURED', True, 0)
        self.assertEqual(self.pay.amount_minor, 54900)

    def body(self, kind='payment.captured', **fields):
        oid = getattr(getattr(self, 'pay', None), 'gateway_order_id', 'order_Phase4HUnknown')
        pid = getattr(self, 'pid', 'pay_Phase4HUnknown')
        entity = dict(entity='payment', id=pid, order_id=oid, amount=54900, currency='INR', captured=True)
        entity.update(fields)
        return dict(entity='event', account_id=ACCOUNT, event=kind, mode='test',
                    created_at=int(timezone.now().timestamp()),
                    payload={'payment': {'entity': entity}, 'order': {'entity': {'id': entity['order_id']}}})

    def post(self, body, event_id=None, signature='valid', content_type='application/json'):
        event_id = event_id or 'evt_'+uuid4().hex
        raw = body if isinstance(body, bytes) else json.dumps(body, separators=(',', ':')).encode()
        if signature in ('valid','previous'):
            key = settings.RAZORPAY_WEBHOOK_SECRET if signature == 'valid' else settings.RAZORPAY_PREVIOUS_WEBHOOK_SECRET
            signature = hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()
        headers = {'HTTP_X_RAZORPAY_EVENT_ID':event_id}
        if signature is not None:
            headers['HTTP_X_RAZORPAY_SIGNATURE'] = signature
        response = APIClient().post(URL, raw, content_type=content_type, **headers)
        return response.status_code, event_id

    def deliver(self, body, **kwargs):
        status, event_id = self.post(body, **kwargs)
        self.assertEqual(status, 200)
        return PaymentWebhookEvent.objects.get(gateway_event_id=event_id)

    def providers(self, observed=None, remote=None, barrier=None):
        observed = observed or self.observed
        remote = remote or self.remote
        def fetch_payment(gateway, pid):
            self.assertFalse(connection.in_atomic_block)
            if isinstance(observed, Exception):
                raise observed
            self.assertEqual(pid, observed.payment_id)
            return observed
        def fetch_order(gateway, oid):
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(oid, self.pay.gateway_order_id)
            if barrier:
                barrier.wait(12)
            return remote
        self.enterContext(patch.object(RazorpayGateway,'fetch_payment',new=fetch_payment))
        self.enterContext(patch.object(RazorpayGateway,'fetch_order',new=fetch_order))

    def worker(self, event, status='PROCESSED', error=''):
        self.assertTrue(webhooks.process_next_event())
        event.refresh_from_db()
        self.assertEqual((event.status,event.error_code),(status,error))

    def stock(self, consumed=False, *, released=False):
        self.order.refresh_from_db()
        self.hold.refresh_from_db()
        self.pay.refresh_from_db()
        inv = Inventory.objects.get(pk=self.stock_id)
        expected = ('CONFIRMED','PAID','CONSUMED',4,0,'CAPTURED','549.00') if consumed else ('PENDING','PENDING','ACTIVE',5,1,'PENDING','0.00')
        if released:
            expected = ('PENDING','PENDING','RELEASED',5,0,'PENDING','0.00')
        self.assertEqual((self.order.status,self.order.payment_status,self.hold.status,inv.quantity,
                          inv.reserved_quantity,self.pay.status,str(self.pay.captured_amount)),expected)
        self.assertEqual(list(VendorSubOrder.objects.filter(order=self.order).values_list('status',flat=True)),[expected[0]])
        self.assertEqual(Payment.objects.filter(order=self.order).count(),1)
        self.assertEqual(self.pay.attempts.filter(is_settlement=True).count(),int(consumed))
        self.assertEqual(StockMovement.objects.filter(
            inventory=inv, movement_type=StockMovement.MovementType.ORDER_FULFILLMENT,
            reference_type="order", reference_id=str(self.order.pk),
        ).count(), int(consumed))

    def review_evidence(self, reason):
        self.assertTrue(self.pay.reconciliation_required)
        self.assertEqual(self.pay.reconciliation_reason, reason)
        attempt = self.pay.attempts.get()
        self.assertEqual((attempt.status, attempt.observed_amount_minor, attempt.observed_currency,
                          attempt.is_settlement, attempt.reconciliation_required),
                         ('CAPTURED', 54900, 'INR', False, True))
        self.assertEqual(attempt.gateway_payment_id, self.pid)
        self.assertIsNotNone(attempt.captured_at)
        self.assertIsNotNone(attempt.gateway_verified_at)
        return attempt

    def callback(self):
        signature = hmac.new(settings.RAZORPAY_KEY_SECRET.encode(),
                             f'{self.pay.gateway_order_id}|{self.pid}'.encode(), hashlib.sha256).hexdigest()
        return authenticated(self.buyer).post(VERIFY.format(self.order.pk),
            dict(razorpay_order_id=self.pay.gateway_order_id, razorpay_payment_id=self.pid,
                 razorpay_signature=signature), format='json')

    def settle_while_locked(self, lock_target, settle, *, deadline=None, before_unlock=None):
        worker_pid = Queue()

        def worker():
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    worker_pid.put(cursor.fetchone()[0])
                return settle()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                lock_target.select_for_update().get()
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    blocker = cursor.fetchone()[0]
                future = pool.submit(worker)
                blocked_pid = worker_pid.get(timeout=5)
                stop = time.monotonic() + 5
                with connection.cursor() as cursor:
                    while True:
                        cursor.execute('SELECT %s = ANY(pg_blocking_pids(%s))', [blocker, blocked_pid])
                        if cursor.fetchone()[0]:
                            break
                        self.assertFalse(future.done(), 'Settlement finished before reaching the held row lock')
                        self.assertLess(time.monotonic(), stop, 'Settlement did not wait on the intended connection')
                        time.sleep(0.01)
                if deadline is not None:
                    self.assertLess(timezone.now(), deadline, 'Settlement did not block before the deadline')
                    while timezone.now() <= deadline:
                        time.sleep(0.02)
                if before_unlock is not None:
                    before_unlock()
            return future.result(timeout=15)

    def test_h_ingress(self):
        good = self.body()
        for body, sign, typ, want in (
            (good,None,'application/json',401),
            (good,'0'*64,'application/json',401),
            (good,'valid','text/plain',415),
            (b'{"account_id":','valid','application/json',400),
            (b'{"account_id":"a","account_id":"b"}','valid','application/json',400),
            (dict(good,account_id='acc_Other'),'valid','application/json',403),
            (dict(good,mode='live'),'valid','application/json',403),
            (b'x'*(settings.PAYMENTS_WEBHOOK_MAX_BYTES+1),'valid','application/json',413),
        ):
            with self.subTest(status=want, signature=sign is not None):
                self.assertEqual(self.post(body,signature=sign,content_type=typ)[0],want)
        self.assertFalse(PaymentWebhookEvent.objects.exists())
        ignored=self.deliver(self.body('subscription.paused'),signature='previous')
        self.assertEqual(ignored.status,'IGNORED')
        self.assertFalse(webhooks.process_next_event())

    def test_h_capture_duplicates_failure_and_vendor_scope(self):
        self.payment()
        with ThreadPoolExecutor(max_workers=4) as pool:
            # Freeze the request body so all threads use byte-identical timestamps.
            body = self.body()
            def identical(_):
                try:
                    return self.post(body,event_id='evt_concurrent')[0]
                finally:
                    connections.close_all()
            self.assertEqual(list(pool.map(identical,range(4))),[200]*4)
        event=PaymentWebhookEvent.objects.get(gateway_event_id='evt_concurrent')
        self.assertEqual(event.status,'RECEIVED')
        self.assertEqual(self.post(body,event_id='evt_concurrent')[0],200)
        self.assertEqual(self.post(self.body(amount=1),event_id='evt_concurrent')[0],409)
        self.stock()
        self.providers()
        with override_settings(MARKETPLACE_PAYMENTS_ENABLED=False):
            self.worker(event)
        self.stock(True)
        for kind in ('payment.authorized','payment.failed','order.paid'):
            older=self.body(kind,captured=False,amount=1)
            older['created_at']-=60
            self.worker(self.deliver(older))
        self.stock(True)
        self.assertEqual(self.pay.attempts.count(),1)
        sub=VendorSubOrder.objects.get(order=self.order)
        path=f'/api/v1/vendor/orders/{sub.pk}/'
        foreign=authenticated(User.objects.get(email='bank-second@example.invalid'))
        self.assertEqual(authenticated(self.owner).get(path).status_code,200)
        self.assertEqual(foreign.get(path).status_code,404)
        self.assertEqual(foreign.get('/api/v1/vendor/orders/').data['count'],0)
        url=f'/api/v1/admin/payments/marketplace/{self.pay.pk}/reconcile/'
        self.assertEqual(foreign.post(url,{'payment_id':self.pid},format='json').status_code,403)

    def test_h_failed_payment(self):
        self.payment()
        self.providers(replace(self.observed,status='FAILED',captured=False),
                       replace(self.remote,status='ATTEMPTED',amount_paid=0,amount_due=54900))
        event=self.deliver(self.body('payment.failed',captured=False))
        self.worker(event)
        self.stock()
        self.assertEqual(self.pay.attempts.get().status,'FAILED')

    def test_h_callback_webhook_race_and_extra_capture(self):
        self.payment()
        event=self.deliver(self.body())
        signature=hmac.new(settings.RAZORPAY_KEY_SECRET.encode(),
                           f'{self.pay.gateway_order_id}|{self.pid}'.encode(),hashlib.sha256).hexdigest()
        with patch.object(RazorpayGateway,'fetch_payment',return_value=self.observed), \
             patch.object(RazorpayGateway,'fetch_order',side_effect=lambda oid: (race.wait(12),self.remote)[1]):
            race=Barrier(2)
            def callback():
                try:
                    return authenticated(self.buyer).post(VERIFY.format(self.order.pk),
                        dict(razorpay_order_id=self.pay.gateway_order_id,razorpay_payment_id=self.pid,
                             razorpay_signature=signature),format='json').status_code
                finally:
                    connections.close_all()
            def webhook():
                try:
                    return webhooks.process_next_event()
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                a,b=pool.submit(callback),pool.submit(webhook)
                self.assertEqual((a.result(25),b.result(25)),(200,True))
        event.refresh_from_db()
        self.assertEqual(event.status,'PROCESSED')
        self.stock(True)
        self.assertEqual(self.pay.attempts.count(),1)
        extra_id='pay_Phase4HExtra'
        self.providers(replace(self.observed,payment_id=extra_id))
        self.worker(self.deliver(self.body(id=extra_id)),error='REVIEW_REQUIRED')
        self.stock(True)
        self.assertEqual(self.pay.reconciliation_reason,'EXTRA_CAPTURE')
        self.assertEqual(self.pay.attempts.count(),2)
        extra=self.pay.attempts.get(gateway_payment_id=extra_id)
        self.assertEqual((extra.status,extra.is_settlement,extra.reconciliation_required),('CAPTURED',False,True))
        route=f'/api/v1/admin/payments/marketplace/{self.pay.pk}/reconcile/'
        self.assertEqual(self.admin_api.post(route,{'payment_id':extra_id},format='json').status_code,200)
        self.stock(True)
        self.assertEqual(self.pay.attempts.count(),2)
        self.assertIsNotNone(self.pay.last_reconciled_at)

    def test_h_late_capture(self):
        self.payment()
        self.providers()
        event_body = self.body()
        event=self.deliver(event_body)
        future=self.order.payment_expires_at+timedelta(seconds=1)
        with patch('payments.marketplace_services.timezone.now',return_value=future):
            self.worker(event,error='REVIEW_REQUIRED')
            self.assertEqual(self.post(event_body,event_id=event.gateway_event_id)[0], 200)
            self.assertFalse(webhooks.process_next_event())
            second_event = self.deliver(self.body('order.paid'))
            self.worker(second_event,error='REVIEW_REQUIRED')
        self.stock()
        attempt = self.review_evidence('LATE_CAPTURE')
        event.refresh_from_db()
        self.assertEqual(event.processing_attempts, 1)
        self.assertEqual((event.attempt_id, second_event.attempt_id), (attempt.pk, attempt.pk))

    def test_h_hold_expired_before_settlement(self):
        self.payment()
        self.providers()
        StockReservation.objects.filter(pk=self.hold.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.worker(self.deliver(self.body()),error='REVIEW_REQUIRED')
        self.stock()
        self.assertEqual(self.pay.reconciliation_reason,'FULFILLMENT_REVIEW')
        self.assertEqual(self.pay.attempts.get().status,'CAPTURED')

    def test_h_settlement_lock_wait_crosses_expiry(self):
        self.payment(short_deadline=True)
        self.providers()
        event=self.deliver(self.body())
        self.assertTrue(self.settle_while_locked(
            Inventory.objects.filter(pk=self.stock_id), webhooks.process_next_event,
            deadline=self.order.payment_expires_at,
        ))
        event.refresh_from_db()
        self.assertEqual((event.status, event.error_code), ('PROCESSED', 'REVIEW_REQUIRED'))
        self.stock()
        self.assertEqual(event.attempt_id, self.review_evidence('FULFILLMENT_REVIEW').pk)

    def test_i_webhook_waits_on_order_lock_past_expiry(self):
        self.payment(short_deadline=True)
        self.providers()
        event = self.deliver(self.body())
        self.assertTrue(self.settle_while_locked(
            Order.objects.filter(pk=self.order.pk), webhooks.process_next_event,
            deadline=self.order.payment_expires_at,
        ))
        event.refresh_from_db()
        self.assertEqual((event.status, event.error_code), ('PROCESSED', 'REVIEW_REQUIRED'))
        self.stock()
        self.assertEqual(event.attempt_id, self.review_evidence('LATE_CAPTURE').pk)

    def test_i_callback_waits_on_reservation_lock_past_hold_expiry(self):
        self.payment(short_deadline=True, hold_only=True)
        self.providers()
        result = self.settle_while_locked(
            StockReservation.objects.filter(pk=self.hold.pk), self.callback, deadline=self.hold.expires_at,
        )
        self.assertEqual(result.status_code, 200, result.data)
        self.assertTrue(result.data['reconciliation_required'])
        self.assertFalse(result.data['is_settlement'])
        self.stock()
        self.assertEqual(str(self.review_evidence('FULFILLMENT_REVIEW').pk), result.data['attempt_id'])

    def test_i_reservation_release_wins_while_capture_waits(self):
        self.payment()
        self.providers()
        event = self.deliver(self.body())
        self.assertTrue(self.settle_while_locked(
            Inventory.objects.filter(pk=self.stock_id), webhooks.process_next_event,
            before_unlock=lambda: release_reservation(reservation=self.hold.pk),
        ))
        event.refresh_from_db()
        self.assertEqual((event.status, event.error_code), ('PROCESSED', 'REVIEW_REQUIRED'))
        self.stock(released=True)
        self.assertEqual(event.attempt_id, self.review_evidence('FULFILLMENT_REVIEW').pk)

    def test_h_amount_and_currency_mismatch(self):
        self.payment()
        for wrong in (dict(amount_minor=54901), dict(currency='USD')):
            with self.subTest(wrong=wrong):
                pid='pay_Mismatch'+uuid4().hex
                with patch.object(RazorpayGateway,'fetch_payment',return_value=replace(self.observed,payment_id=pid,**wrong)), \
                     patch.object(RazorpayGateway,'fetch_order',return_value=self.remote):
                    self.worker(self.deliver(self.body(id=pid)),error='REVIEW_REQUIRED')
                self.stock()
                self.assertEqual(self.pay.reconciliation_reason,'GATEWAY_AMOUNT_MISMATCH')
                self.assertTrue(self.pay.attempts.get(gateway_payment_id=pid).reconciliation_required)

    def test_h_unknown_payment(self):
        self.payment()
        self.providers(GatewayError('gateway_unavailable'))
        event=self.deliver(self.body(id='pay_Phase4HUnknownPayment'))
        self.worker(event,'RETRY_PENDING','PROVIDER_UNAVAILABLE')
        self.stock()
        self.assertEqual(self.pay.attempts.get().status,'UNKNOWN')
        PaymentWebhookEvent.objects.filter(pk=event.pk).update(next_retry_at=timezone.now()-timedelta(seconds=1))
        self.worker(event,'DEAD_LETTER','PROVIDER_UNAVAILABLE')
        self.assertEqual(event.processing_attempts,2)
        self.assertEqual(self.pay.attempts.count(),1)

    def test_h_rollback_before_inbox_commit(self):
        self.payment()
        self.providers()
        event=self.deliver(self.body())
        save=PaymentWebhookEvent._save_financial_state
        def fail_if_processed(row,*args,**kw):
            if row.status=='PROCESSED':
                raise IntegrityError('synthetic inbox persistence failure')
            return save(row,*args,**kw)
        with patch.object(PaymentWebhookEvent,'_save_financial_state',new=fail_if_processed):
            self.worker(event,'RETRY_PENDING','VERIFICATION_PENDING')
        self.stock()
        self.assertFalse(self.pay.attempts.exists())
        self.assertIsNone(event.attempt_id)
        PaymentWebhookEvent.objects.filter(pk=event.pk).update(next_retry_at=timezone.now()-timedelta(seconds=1))
        self.worker(event)
        self.stock(True)

    def test_h_unmatched_order_worker_retries(self):
        event=self.deliver(self.body())
        self.expect_retry_not_exception(event,'unmatched_order')

    def test_h_capture_before_provider_payment_visible(self):
        self.payment()
        self.providers(replace(self.observed,status='AUTHORIZED',captured=False),
                       replace(self.remote,status='ATTEMPTED',amount_paid=0,amount_due=54900))
        event=self.deliver(self.body())
        self.expect_retry_not_exception(event,'capture_not_visible')

    def test_h_capture_before_provider_order_paid(self):
        self.payment()
        self.providers(remote=replace(self.remote,status='ATTEMPTED',amount_paid=0,amount_due=54900))
        event=self.deliver(self.body())
        self.expect_retry_not_exception(event,'order_not_yet_paid')

    def test_h_gateway_payment_identity_mismatch(self):
        self.payment()
        self.providers(replace(self.observed,order_id='order_DifferentVendor'))
        event=self.deliver(self.body())
        self.expect_retry_not_exception(event,'gateway_payment_mismatch')

    def expect_retry_not_exception(self,event,expected):
        try:
            self.assertTrue(webhooks.process_next_event())
        except PaymentError as exc:
            event.refresh_from_db()
            if hasattr(self,'pay'):
                self.stock()
                self.assertFalse(self.pay.attempts.exists())
            self.fail(f'Unhandled {exc.code}; expected to handle {expected}; inbox={event.status}, attempts={event.processing_attempts}, next_retry_at={event.next_retry_at!r}')
        event.refresh_from_db()
        self.assertEqual((event.status,event.error_code,event.processing_attempts),
                         ('RETRY_PENDING','VERIFICATION_PENDING',1))
        self.assertIsNotNone(event.next_retry_at)
