from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Content & CMS


# Content Index Endpoint
@extend_schema(exclude=True)
class ContentIndexView(APIView):
    """
    Health check and index endpoint for Content & CMS.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "content",
            "name": "Content & CMS",
            "status": "ready"
        })
