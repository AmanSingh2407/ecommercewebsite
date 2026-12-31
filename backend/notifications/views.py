from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Notifications & Alerts


# Notifications Index Endpoint
@extend_schema(exclude=True)
class NotificationsIndexView(APIView):
    """
    Health check and index endpoint for Notifications & Alerts.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "notifications",
            "name": "Notifications & Alerts",
            "status": "ready"
        })
