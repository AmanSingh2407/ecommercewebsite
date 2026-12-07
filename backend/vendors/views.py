from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Vendor & Seller Marketplace


@extend_schema(exclude=True)
class VendorsIndexView(APIView):
    """
    Health check and index endpoint for Vendor & Seller Marketplace.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "vendors",
            "name": "Vendor & Seller Marketplace",
            "status": "ready"
        })
