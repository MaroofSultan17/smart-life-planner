from django.http import JsonResponse
from django.views import defaults
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as drf_exception_handler

ERROR_CODES = {
    400: "invalid_request",
    401: "authentication_required",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    503: "service_unavailable",
}


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    details = response.data
    if isinstance(exc, ValidationError):
        response.status_code = 422
        error = {
            "code": "validation_error",
            "message": "Check the submitted values.",
            "fields": details,
        }
    else:
        error = {
            "code": ERROR_CODES.get(response.status_code, "request_failed"),
            "message": str(details.get("detail", "The request could not be completed.")),
        }
    response.data = {"error": error}

    return response


def bad_request(request, exception):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"error": {"code": "invalid_request", "message": "The request is invalid."}},
            status=400,
        )

    return defaults.bad_request(request, exception)


def not_found(request, exception):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"error": {"code": "not_found", "message": "The requested resource was not found."}},
            status=404,
        )

    return defaults.page_not_found(request, exception)


def server_error(request):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"error": {"code": "server_error", "message": "The request could not be completed."}},
            status=500,
        )

    return defaults.server_error(request)
