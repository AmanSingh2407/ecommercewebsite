from drf_spectacular.utils import extend_schema
from rest_framework import viewsets, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

# Views for Shopping Cart


@extend_schema(exclude=True)
class CartIndexView(APIView):
    """
    Health check and index endpoint for Shopping Cart.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            "module": "cart",
            "name": "Shopping Cart",
            "status": "ready"
        })
