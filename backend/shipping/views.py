from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Shipping & Logistics


@extend_schema(exclude=True)
class ShippingIndexView(APIView):
    """
    Health check and index endpoint for Shipping & Logistics.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "shipping",
            "name": "Shipping & Logistics",
            "status": "ready"
        })
