import logging

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


@require_safe
def health_live(request):
    """
    Liveness probe: confirms the Django application process is running.
    Does not touch the database or expose internal details.
    """
    response = JsonResponse({"status": "ok"}, status=200)
    response["Cache-Control"] = "no-store"
    return response


@require_safe
def health_ready(request):
    """
    Readiness probe: verifies the application process and database connectivity.
    Returns a generic 503 payload on failure without leaking SQL errors or secrets.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        logger.exception("Readiness health check database probe failed.")
        response = JsonResponse(
            {"status": "unavailable", "database": "unavailable"},
            status=503,
        )
        response["Cache-Control"] = "no-store"
        return response

    response = JsonResponse({"status": "ok", "database": "ok"}, status=200)
    response["Cache-Control"] = "no-store"
    return response
