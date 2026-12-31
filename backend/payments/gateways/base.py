"""Only normalized non-sensitive fields cross the provider boundary."""
from dataclasses import dataclass
from typing import Protocol


# Order Intent
@dataclass(frozen=True)
class OrderIntent:
    amount_minor: int
    currency: str
    receipt: str


# Gateway Order
@dataclass(frozen=True)
class GatewayOrder:
    order_id: str
    amount_minor: int
    currency: str
    receipt: str
    status: str
    amount_paid: int | None = None
    amount_due: int | None = None


# Gateway Payment
@dataclass(frozen=True)
class GatewayPayment:
    payment_id: str
    order_id: str
    amount_minor: int
    currency: str
    status: str
    captured: bool | None = None
    refunded_minor: int | None = None


# Gateway Refund
@dataclass(frozen=True)
class GatewayRefund:
    refund_id: str
    payment_id: str
    amount_minor: int
    currency: str
    receipt: str
    status: str


# Gateway
class Gateway(Protocol):
    def create_refund(self, payment_id: str, amount_minor: int, currency: str, receipt: str) -> GatewayRefund: ...
    def fetch_refund(self, refund_id: str) -> GatewayRefund: ...

    name: str
    mode: str
    currencies: frozenset[str]

    def public_key_id(self) -> str: ...
    # Input Validation
    def validate(self, intent: OrderIntent) -> None: ...
    def valid_order_id(self, order_id: str) -> bool: ...
    def create_order(self, intent: OrderIntent) -> GatewayOrder: ...
    def fetch_order(self, order_id: str) -> GatewayOrder: ...
    def list_payment_ids(self, order_id: str) -> tuple[str, ...]: ...
    def fetch_payment(self, payment_id: str) -> GatewayPayment: ...
    def verify_signature(self, *, stored_order_id: str, reported_order_id: str,
                         payment_id: str, signature: str) -> bool: ...
