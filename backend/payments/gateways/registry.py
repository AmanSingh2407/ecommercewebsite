from django.conf import settings

from .base import Gateway
from .exceptions import GatewayError


# Get Gateway
def get_gateway() -> Gateway:
    if settings.PAYMENTS_ONLINE_ENABLED is not True:
        raise GatewayError("online_disabled")
    if settings.PAYMENTS_DEFAULT_GATEWAY != "razorpay":
        raise GatewayError("unsupported_gateway")
    from .razorpay import RazorpayGateway
    return RazorpayGateway()


# Get Verification Gateway
def get_verification_gateway() -> Gateway:
    """Read-only client independent of customer payment initiation."""
    if settings.PAYMENTS_VERIFICATION_ENABLED is not True or settings.PAYMENTS_DEFAULT_GATEWAY != "razorpay":
        raise GatewayError("verification_disabled")
    from .razorpay import RazorpayGateway
    return RazorpayGateway(read_only=True)


# Get Refund Gateway
def get_refund_gateway() -> Gateway:
    if not settings.PAYMENTS_REFUNDS_ENABLED or settings.PAYMENTS_DEFAULT_GATEWAY != "razorpay":
        raise GatewayError("refund_disabled")
    from .razorpay import RazorpayGateway
    return RazorpayGateway(refund_only=True)
