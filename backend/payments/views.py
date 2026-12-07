from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Payment Integrations


@extend_schema(exclude=True)
class PaymentsIndexView(APIView):
    """
    Health check and index endpoint for Payment Integrations.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "payments",
            "name": "Payment Integrations",
            "status": "ready"
        })
