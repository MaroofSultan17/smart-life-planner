import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from smtplib import SMTPException
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.db import close_old_connections, connections
from django.test import Client
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

pytestmark = pytest.mark.django_db
PASSWORD = "Cedar!River-Route-48"
NEW_PASSWORD = "Canyon!Station-Route-92"


@pytest.fixture(autouse=True)
def reset_settings(settings):
    settings.MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
    settings.PASSWORD_RESET_ENABLED = True
    settings.PASSWORD_RESET_ORIGIN = "https://planner.example.com"


@pytest.fixture
def user():
    return get_user_model().objects.create_user("traveller@example.com", PASSWORD)


def request_reset(client, email="traveller@example.com"):
    return client.post(reverse("accounts:password_reset"), {"email": email})


def token_url(user):
    return reverse(
        "accounts:password_reset_confirm",
        kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": default_token_generator.make_token(user),
        },
    )


def new_password(password=NEW_PASSWORD):
    return {"new_password1": password, "new_password2": password}


def test_reset_email_journey_changes_password_revokes_sessions_and_prevents_reuse(client, user):
    old_session = Client()
    old_session.force_login(user)
    assert (
        reverse("accounts:password_reset").encode() in client.get(reverse("accounts:login")).content
    )
    response = request_reset(client, " TRAVELLER@EXAMPLE.COM ")
    assert response.url == reverse("accounts:password_reset_done")
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == [user.email]
    assert "15 minutes" in message.body
    link = re.search(r"https://planner\.example\.com(/reset-password/\S+)", message.body)[1]
    assert message.alternatives and link in message.alternatives[0].content
    user.refresh_from_db()
    assert user.check_password(PASSWORD)
    response = client.get(link)
    assert response.status_code == 302 and "/set-password/" in response.url
    form_url = response.url
    assert b"Choose a new password" in client.get(form_url).content
    assert "no-store" in response["Cache-Control"]
    assert client.post(form_url, new_password()).url == reverse("accounts:password_reset_complete")
    assert "_auth_user_id" not in client.session
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD) and not user.check_password(PASSWORD)
    assert old_session.get(reverse("accounts:settings")).status_code == 302
    assert b"This link is unavailable" in client.get(link).content
    assert b"This link is unavailable" in client.post(form_url, new_password(PASSWORD)).content
    assert client.login(email=user.email, password=NEW_PASSWORD)
    assert not client.login(email=user.email, password=PASSWORD)


@pytest.mark.parametrize("state", ["unknown", "inactive", "unusable", "active"])
def test_reset_does_not_disclose_account_status(client, user, state):
    email = user.email
    if state == "unknown":
        email = "absent@example.com"
    elif state == "inactive":
        user.is_active = False
        user.save()
    elif state == "unusable":
        user.set_unusable_password()
        user.save()
    response = request_reset(client, email)
    assert response.url == reverse("accounts:password_reset_done")
    assert len(mail.outbox) == (1 if state == "active" else 0)
    assert b"If an active account matches" in client.get(response.url).content


@pytest.mark.parametrize("password", ["short", "password", "x" * 129])
def test_reset_uses_password_validators_and_never_redisplays_password(client, user, password):
    form_url = client.get(token_url(user)).url
    response = client.post(form_url, new_password(password))
    assert response.context["form"].errors
    assert f'value="{password}"'.encode() not in response.content
    user.refresh_from_db()
    assert user.check_password(PASSWORD)


def test_reset_rejects_mismatch_and_preserves_accessible_form(client, user):
    form_url = client.get(token_url(user)).url
    response = client.post(form_url, {"new_password1": NEW_PASSWORD, "new_password2": PASSWORD})
    assert response.context["form"].errors["new_password2"]
    assert b'aria-controls="id_new_password1"' in response.content
    assert b'data-password-match="id_new_password1"' in response.content
    assert response.content.count(b'id="id_new_password2_error"') == 1


def test_expired_tampered_and_deactivated_links_are_rejected(client, user):
    link = token_url(user)
    assert b"This link is unavailable" in client.get(link[:-2] + "xx/").content
    future = datetime.now() + timedelta(seconds=901)
    with patch.object(default_token_generator, "_now", return_value=future):
        assert b"This link is unavailable" in client.get(link).content
    user.is_active = False
    user.save()
    assert b"This link is unavailable" in client.get(link).content


def test_reset_posts_require_csrf(user):
    client = Client(enforce_csrf_checks=True)
    assert request_reset(client).status_code == 403
    form_url = client.get(token_url(user)).url
    assert client.post(form_url, new_password()).status_code == 403


@pytest.mark.parametrize("vary", ["account", "peer"])
def test_reset_limits_account_and_ip_even_when_already_logged_in(user, vary):
    for index in range(6):
        peer = f"192.0.2.{index}" if vary == "peer" else "192.0.2.1"
        email = f"person{index}@example.com" if vary == "account" else user.email
        client = Client(REMOTE_ADDR=peer)
        client.force_login(user)
        response = request_reset(client, email)
        assert response.status_code == (302 if index < 5 else 429)
    assert 0 < int(response["Retry-After"]) <= 3600


def test_reset_rejects_invalid_email_and_uses_configured_origin(client, user):
    for email in ["invalid", "a" * 250 + "@example.com"]:
        assert request_reset(client, email).context["form"].errors["email"]
    request_reset(client)
    assert "https://planner.example.com/" in mail.outbox[0].body
    assert "testserver" not in mail.outbox[0].body


def test_unconfigured_email_is_explicitly_unavailable_without_account_disclosure(
    client, user, settings
):
    settings.PASSWORD_RESET_ENABLED = False
    for email in [user.email, "absent@example.com"]:
        response = request_reset(client, email)
        assert response.status_code == 503
        assert b"Email recovery is currently unavailable" in response.content
    assert not mail.outbox


def test_delivery_failure_has_generic_response_and_logs_no_private_data(client, user, caplog):
    with patch("accounts.forms.EmailMultiAlternatives.send", side_effect=SMTPException(user.email)):
        response = request_reset(client)
    assert response.url == reverse("accounts:password_reset_done")
    assert "delivery failed" in caplog.text
    assert user.email not in caplog.text
    assert not mail.outbox


@pytest.mark.django_db(transaction=True)
def test_concurrent_submissions_cannot_reuse_reset_link(user):
    link = token_url(user)
    clients = [Client(), Client()]
    form_urls = [client.get(link).url for client in clients]
    barrier = Barrier(2)

    def submit(index):
        close_old_connections()
        try:
            barrier.wait(timeout=15)
            return clients[index].post(form_urls[index], new_password()).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 302]
