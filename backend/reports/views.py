from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Reports & Analytics

# Reports Index Endpoint
@extend_schema(exclude=True)
class ReportsIndexView(APIView):
    """
    Health check and index endpoint for Reports & Analytics.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "reports",
            "name": "Reports & Analytics",
            "status": "ready"
        })
