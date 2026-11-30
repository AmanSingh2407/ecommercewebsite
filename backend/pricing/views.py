from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Pricing & Discounts


class PricingIndexView(APIView):
    """
    Health check and index endpoint for Pricing & Discounts.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "pricing",
            "name": "Pricing & Discounts",
            "status": "ready"
        })
