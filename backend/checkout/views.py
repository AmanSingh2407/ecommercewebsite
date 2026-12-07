from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Checkout Flow


@extend_schema(exclude=True)
class CheckoutIndexView(APIView):
    """
    Health check and index endpoint for Checkout Flow.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "checkout",
            "name": "Checkout Flow",
            "status": "ready"
        })
