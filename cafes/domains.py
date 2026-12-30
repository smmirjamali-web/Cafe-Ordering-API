from django.conf import settings
from django.http import Http404
from django.http.request import split_domain_port

from .models import CafeDomain


class CafeDomainMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not settings.CAFE_DOMAIN_ROUTING:
            return None
        hostname, _ = split_domain_port(request.get_host())
        if hostname in settings.CAFE_PLATFORM_HOSTS:
            return None
        domain = CafeDomain.objects.filter(hostname=hostname).select_related("cafe").only("is_active", "cafe__slug").first()
        request.cafe_domain = domain
        if domain is None:
            if hostname in settings.ALLOWED_HOSTS:
                return None
            raise Http404()
        if any(request.path.startswith(prefix) for prefix in (settings.STATIC_URL, settings.MEDIA_URL) if prefix):
            return None
        match = request.resolver_match
        scoped = match.namespaces and match.namespaces[0] in {"cafes", "storefront"}
        if not domain.is_active or not scoped:
            raise Http404()
        # Resolve by both host and path. The path alone cannot select another café on this host.
        slug = view_kwargs.get("cafe_slug")
        if slug and domain.cafe.slug != slug:
            raise Http404()
        return None
