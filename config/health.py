import logging
from time import monotonic
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


class RequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = monotonic()
        request.request_id = uuid4().hex
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        elapsed_ms = round((monotonic() - started) * 1000)
        if response.status_code >= 500 or elapsed_ms >= 1000:
            route = request.resolver_match.view_name if request.resolver_match else "unmatched"
            logger.warning("request_id=%s route=%s method=%s status=%s duration_ms=%s",
                           request.request_id, route, request.method, response.status_code, elapsed_ms)
        return response


@never_cache
@require_safe
def live(request):
    return JsonResponse({"status": "ok"})


@never_cache
@require_safe
def ready(request):
    dependency = "database"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        dependency = "cache"
        cache.get("health:readiness")
    except Exception as exc:
        logger.warning("readiness dependency=%s error_type=%s", dependency, type(exc).__name__)
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
