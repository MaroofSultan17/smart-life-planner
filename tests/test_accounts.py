from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import ModuleType

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import close_old_connections, connections
from django.test import Client, override_settings
from django.urls import path, reverse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

PASSWORD = "Cedar!River-Route-48"


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("traveller@example.com", PASSWORD)


def signup(client, email="new@example.com", password=PASSWORD):
    return client.post(
        reverse("accounts:signup"),
        {"email": email, "password1": password, "password2": password},
    )


def login(client, email="traveller@example.com", password=PASSWORD, **extra):
    return client.post(
        reverse("accounts:login"), {"username": email, "password": password, **extra}
    )


@pytest.mark.django_db
def test_signup_normalizes_hashes_and_opens_private_dashboard(client):
    response = signup(client, " New@Example.COM ")
    assert response.url == reverse("money:dashboard")
    user = get_user_model().objects.get()
    assert user.email == "new@example.com"
    assert user.password != PASSWORD and user.check_password(PASSWORD)
    response = client.get(response.url)
    assert response.status_code == 200
    assert b"Set opening funds" in response.content
    assert client.get(reverse("core:home")).url == reverse("money:dashboard")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "email,password",
    [
        ("invalid", PASSWORD),
        ("a" * 250 + "@example.com", PASSWORD),
        ("new@example.com", "short"),
        ("new@example.com", "x" * 129),
    ],
)
def test_signup_rejects_invalid_input_without_redisplaying_password(client, email, password):
    response = signup(client, email, password)
    assert response.status_code == 200
    assert response.context["form"].errors
    assert not get_user_model().objects.exists()
    assert f'value="{password}"'.encode() not in response.content


def test_duplicate_signup_preserves_email_without_creating_user(client, user):
    response = signup(client, " TRAVELLER@EXAMPLE.COM ")
    assert response.context["form"].errors["email"]
    assert get_user_model().objects.count() == 1
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_signup_is_a_validation_error(monkeypatch):
    from accounts.forms import SignupForm

    barrier = Barrier(2)
    original_save = SignupForm.save

    def synchronized_save(self, *args, **kwargs):
        barrier.wait(timeout=15)
        return original_save(self, *args, **kwargs)

    monkeypatch.setattr(SignupForm, "save", synchronized_save)

    def submit(peer):
        close_old_connections()
        try:
            client = Client(REMOTE_ADDR=peer)
            response = signup(client)
            if response.status_code == 200:
                assert response.context["form"].errors["email"]
            return response.status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, ["192.0.2.1", "192.0.2.2"])) == [200, 302]
    assert get_user_model().objects.filter(email="new@example.com").count() == 1


def test_login_logout_safe_return_and_generic_errors(client, user):
    response = login(client, password="wrong")
    assert b"Email or password is wrong" in response.content
    assert "_auth_user_id" not in client.session
    assert login(client, " TRAVELLER@Example.COM ", next="https://example.org/").url == reverse(
        "money:dashboard"
    )
    assert client.get(reverse("accounts:logout")).status_code == 405
    assert client.post(reverse("accounts:logout")).status_code == 302
    assert client.get(reverse("accounts:settings")).status_code == 302
    assert login(client, next=reverse("accounts:settings")).url == reverse("accounts:settings")


def test_inactive_credentials_and_existing_session_are_rejected(client, user):
    client.force_login(user)
    user.is_active = False
    user.save()
    assert client.get(reverse("trips:trip_list")).status_code == 302
    response = login(client)
    assert b"Email or password is wrong" in response.content
    assert (
        "_auth_user_id" not in client.session
        or client.get(reverse("accounts:settings")).status_code == 302
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name", ["trips:trip_list", "accounts:settings", "accounts:password_change"]
)
def test_private_pages_require_login(client, name):
    assert client.get(reverse(name)).url.startswith(reverse("accounts:login"))


def test_settings_only_displays_the_current_account(client, user):
    get_user_model().objects.create_user("other@example.com", PASSWORD)
    client.force_login(user)
    response = client.get(reverse("accounts:settings"), {"user": "other@example.com"})
    assert b"traveller@example.com" in response.content
    assert b"other@example.com" not in response.content
    assert (
        client.post(reverse("accounts:settings"), {"email": "other@example.com"}).status_code == 405
    )


def test_password_change_checks_current_password_and_preserves_session(client, user):
    client.force_login(user)
    url = reverse("accounts:password_change")
    new_password = "Canyon!Station-Route-92"
    payload = {
        "old_password": "wrong",
        "new_password1": new_password,
        "new_password2": new_password,
    }
    assert client.post(url, payload).context["form"].errors
    user.refresh_from_db()
    assert user.check_password(PASSWORD)
    payload["old_password"] = PASSWORD
    assert client.post(url, payload).url == reverse("accounts:settings")
    assert client.get(reverse("accounts:settings")).status_code == 200
    client.logout()
    assert login(client, password=PASSWORD).status_code == 200
    assert login(client, password=new_password).status_code == 302


def test_csrf_is_required_for_public_and_private_account_writes(user):
    client = Client(enforce_csrf_checks=True)
    assert signup(client).status_code == 403
    assert login(client).status_code == 403
    client.force_login(user)
    assert client.post(reverse("accounts:logout")).status_code == 403
    assert client.post(reverse("accounts:password_change"), {}).status_code == 403


def test_real_drf_session_auth_rejects_anonymous_inactive_and_missing_csrf(user):
    class PrivateView(APIView):
        def post(self, request):
            return Response({"email": request.user.email})

    urlconf = ModuleType("account_session_probe")
    urlconf.urlpatterns = [path("probe/", PrivateView.as_view())]
    client = APIClient(enforce_csrf_checks=True)
    with override_settings(ROOT_URLCONF=urlconf):
        assert client.post("/probe/", {}).status_code == 403
        client.force_login(user)
        assert client.post("/probe/", {}).status_code == 403
        client.cookies["csrftoken"] = "a" * 32
        assert client.post("/probe/", {}, HTTP_X_CSRFTOKEN="a" * 32).status_code == 200
        user.is_active = False
        user.save()
        assert client.post("/probe/", {}, HTTP_X_CSRFTOKEN="a" * 32).status_code == 403


def test_login_throttle_shares_limits_with_admin_and_expires(client, user):
    from accounts.models import AuthAttemptWindow

    for _ in range(5):
        assert login(client, password="wrong").status_code == 200
    response = login(client)
    assert response.status_code == 429
    assert 0 < int(response["Retry-After"]) <= 900
    assert (
        client.post(
            reverse("admin:login"), {"username": user.email, "password": "wrong"}
        ).status_code
        == 429
    )
    AuthAttemptWindow.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert login(client).status_code == 302


@pytest.mark.django_db
def test_signup_throttle_and_untrusted_forwarded_ip(client):
    for _ in range(5):
        assert signup(client, "invalid").status_code == 200
    response = client.post(reverse("accounts:signup"), {}, HTTP_X_FORWARDED_FOR="192.0.2.10")
    assert response.status_code == 429
    assert int(response["Retry-After"]) <= 3600


def test_successful_login_does_not_use_failed_attempt_quota(client, user):
    for _ in range(6):
        assert login(client).status_code == 302
        client.logout()


@pytest.mark.django_db
@pytest.mark.parametrize("vary", ["account", "peer"])
def test_login_limits_account_and_peer_independently(vary):
    for index in range(6):
        peer = f"192.0.2.{index}" if vary == "peer" else "192.0.2.1"
        email = f"person{index}@example.com" if vary == "account" else "person@example.com"
        response = login(Client(REMOTE_ADDR=peer), email, "wrong")
        assert response.status_code == (200 if index < 5 else 429)


@pytest.mark.django_db
def test_login_limit_uses_the_configured_client_ip_header(settings):
    settings.CLIENT_IP_META = "HTTP_X_REAL_IP"
    for index in range(6):
        client = Client(REMOTE_ADDR="10.0.0.1", HTTP_X_REAL_IP=f"192.0.2.{index}")
        assert login(client, f"person{index}@example.com", "wrong").status_code == 200


def test_admin_respects_model_permissions_and_prevents_privilege_escalation(client, user):
    users_url = reverse("admin:accounts_user_changelist")
    client.force_login(user)
    assert client.get(users_url).status_code == 302
    staff = get_user_model().objects.create_user("staff@example.com", PASSWORD, is_staff=True)
    client.force_login(staff)
    assert client.get(users_url).status_code == 403
    staff.user_permissions.add(
        *Permission.objects.filter(
            content_type__app_label="accounts", codename__in=["view_user", "change_user"]
        )
    )
    assert client.get(users_url).status_code == 200
    response = client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "email": "attacker@example.com",
            "is_active": "on",
            "is_superuser": "on",
            "is_staff": "on",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    user.refresh_from_db()
    assert user.email == "traveller@example.com"
    assert not user.is_staff and not user.is_superuser
    session = Client()
    session.force_login(user)
    assert (
        client.post(
            reverse("admin:accounts_user_change", args=[user.pk]), {"_save": "Save"}
        ).status_code
        == 302
    )
    assert session.get(reverse("trips:trip_list")).status_code == 302
    assert client.get(reverse("admin:auth_user_password_change", args=[user.pk])).status_code == 403
    assert client.get(reverse("admin:accounts_user_delete", args=[user.pk])).status_code == 403


@pytest.mark.django_db(transaction=True)
def test_parallel_login_limit_cannot_exceed_five_reservations():
    from accounts.rate_limits import AttemptLimitExceeded, reserve_attempts

    barrier = Barrier(8)

    def reserve(_):
        close_old_connections()
        try:
            barrier.wait(timeout=15)
            try:
                reserve_attempts("login", ["account:someone@example.com"], 5, 900)
                return True
            except AttemptLimitExceeded:
                return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(8))) == 5
