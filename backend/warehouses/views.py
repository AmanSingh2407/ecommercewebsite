from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Warehouse Management


@extend_schema(exclude=True)
class WarehousesIndexView(APIView):
    """
    Health check and index endpoint for Warehouse Management.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "warehouses",
            "name": "Warehouse Management",
            "status": "ready"
        })
