from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Integrations & Adapters


# Integrations Index Endpoint
@extend_schema(exclude=True)
class IntegrationsIndexView(APIView):
    """
    Health check and index endpoint for Integrations & Adapters.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "integrations",
            "name": "Integrations & Adapters",
            "status": "ready"
        })
