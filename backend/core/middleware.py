
from urllib.parse import urlsplit

from django.http import JsonResponse

from tenants.models import Tenant, Domain


class TenantMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        host = request.get_host().lower()

        domain = Domain.objects.select_related("tenant").filter(
            domain__iexact=host,
            is_verified=True,
        ).first()

        if domain:
            tenant = domain.tenant

            if tenant.status != Tenant.Status.ACTIVE:
                return JsonResponse(
                    {"detail": "This store is inactive."},
                    status=403
                )

            request.tenant = tenant

        else:
            request.tenant = None

        return self.get_response(request)
