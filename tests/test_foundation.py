import pytest
from config.api_errors import exception_handler, server_error
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.exceptions import MethodNotAllowed, ParseError, Throttled, ValidationError


def test_page_and_liveness(client):
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert b"Smart Life Planner" in response.content
    assert client.get(reverse("health")).json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api/schema/", "/api/docs/"])
def test_documentation_is_private(client, path):
    assert client.get(path).status_code == 403


@pytest.mark.parametrize(
    ("exception", "status", "code", "header", "value"),
    [
        (
            ValidationError({"amount_minor": ["Must be an integer."]}),
            422,
            "validation_error",
            None,
            None,
        ),
        (ParseError(), 400, "invalid_request", None, None),
        (MethodNotAllowed("DELETE"), 405, "method_not_allowed", None, None),
        (Throttled(wait=3), 429, "rate_limited", "Retry-After", "3"),
    ],
)
def test_api_errors_preserve_status_and_headers(exception, status, code, header, value):
    response = exception_handler(exception, {})
    assert response.status_code == status
    assert response.data["error"]["code"] == code
    if header:
        assert response[header] == value


def test_routing_and_unexpected_api_errors_are_safe(client, settings, rf):
    settings.DEBUG = False
    settings.SECURE_SSL_REDIRECT = False
    response = client.get("/api/v1/missing/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert server_error(rf.get("/api/v1/missing/")).status_code == 500
    assert exception_handler(RuntimeError("internal detail"), {}) is None


@pytest.mark.django_db
def test_initial_user_identity_has_one_normalized_unique_email():
    users = get_user_model().objects
    user = users.create_user(" Person@Example.COM ", password="local-test-password")
    assert user.email == "person@example.com"
    assert users.get_by_natural_key("PERSON@EXAMPLE.COM") == user
    assert user.check_password("local-test-password")
    with pytest.raises(IntegrityError), transaction.atomic():
        users.create_user("PERSON@example.com")


@pytest.mark.django_db
def test_staff_can_open_schema_and_swagger(client):
    user = get_user_model().objects.create_user("staff@example.com", is_staff=True)
    client.force_login(user)
    assert client.get("/api/schema/").status_code == 200
    response = client.get("/api/docs/")
    assert response.status_code == 200
    assert b"drf_spectacular_sidecar" in response.content


def test_dispatch_preserves_allowed_methods():
    from rest_framework.response import Response
    from rest_framework.test import APIRequestFactory
    from rest_framework.views import APIView

    class ReadOnlyView(APIView):
        permission_classes = []

        def get(self, request):
            return Response({})

    response = ReadOnlyView.as_view()(APIRequestFactory().delete("/api/v1/example/"))
    assert response.status_code == 405
    assert "GET" in response["Allow"]
    assert response.data["error"]["code"] == "method_not_allowed"


@pytest.mark.parametrize(
    "invalid_environment",
    [
        {"DJANGO_DEBUG": "yes"},
        {"DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": ""},
        {"DATABASE_URL": "sqlite:///:memory:"},
    ],
)
def test_settings_reject_unsafe_configuration(monkeypatch, invalid_environment):
    import runpy
    from pathlib import Path

    from django.core.exceptions import ImproperlyConfigured

    for name, value in invalid_environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ImproperlyConfigured):
        runpy.run_path(str(Path(__file__).parents[1] / "web/config/settings.py"))
