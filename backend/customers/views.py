from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Customer Management


@extend_schema(exclude=True)
class CustomersIndexView(APIView):
    """
    Health check and index endpoint for Customer Management.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "customers",
            "name": "Customer Management",
            "status": "ready"
        })
