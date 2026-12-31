from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Promotions & Coupons


# Promotions Index Endpoint
@extend_schema(exclude=True)
class PromotionsIndexView(APIView):
    """
    Health check and index endpoint for Promotions & Coupons.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "promotions",
            "name": "Promotions & Coupons",
            "status": "ready"
        })
