import math
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.shortcuts import render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from accounts.models import AuthAttemptWindow


class AttemptLimitExceeded(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__("Too many attempts.")


def reserve_attempts(scope, identifiers, limit, duration_seconds):
    """Reserve before password work so concurrent requests cannot bypass the limit."""
    now = timezone.now()
    keys = sorted(
        {salted_hmac(scope, value, algorithm="sha256").hexdigest() for value in identifiers}
    )
    reservations = []
    with transaction.atomic():
        for key in keys:
            window, _ = AuthAttemptWindow.objects.select_for_update().get_or_create(
                key=key, defaults={"expires_at": now + timedelta(seconds=duration_seconds)}
            )
            if window.expires_at <= now:
                window.attempts = 0
                window.expires_at = now + timedelta(seconds=duration_seconds)
            if window.attempts >= limit:
                raise AttemptLimitExceeded(
                    max(1, math.ceil((window.expires_at - now).total_seconds()))
                )
            window.attempts += 1
            window.save(update_fields=["attempts", "expires_at"])
            reservations.append((key, window.expires_at))

    return reservations


def limit_auth_attempts(view=None, *, signup=False, password_reset=False):
    def decorate(view_func):
        @wraps(view_func)
        @never_cache
        @sensitive_post_parameters("password", "password1", "password2")
        @csrf_protect
        def wrapped(request, *args, **kwargs):
            if request.method != "POST":
                return view_func(request, *args, **kwargs)

            identifiers = ["ip:" + request.META.get(settings.CLIENT_IP_META, "unknown")]
            scope, duration = ("signup", 3600) if signup else ("login", 900)
            if password_reset:
                scope, duration = "password_reset", 3600
                identifiers.append("account:" + request.POST.get("email", "").strip().lower())
            elif not signup:
                identifiers.append("account:" + request.POST.get("username", "").strip().lower())
            try:
                reservations = reserve_attempts(scope, identifiers, 5, duration)
            except AttemptLimitExceeded as exc:
                response = render(
                    request,
                    "accounts/rate_limited.html",
                    {"retry_after": exc.retry_after},
                    status=429,
                )
                response["Retry-After"] = str(exc.retry_after)
                return response

            response = view_func(request, *args, **kwargs)
            if (
                not signup
                and not password_reset
                and response.status_code == 302
                and request.user.is_authenticated
            ):
                for key, expires_at in reservations:
                    AuthAttemptWindow.objects.filter(
                        key=key, expires_at=expires_at, attempts__gt=0
                    ).update(attempts=F("attempts") - 1)
            # Skip windows locked by another login; cleanup must not block authentication.
            with transaction.atomic():
                expired_keys = list(
                    AuthAttemptWindow.objects.select_for_update(skip_locked=True)
                    .filter(expires_at__lte=timezone.now())
                    .order_by("key")
                    .values_list("key", flat=True)[:100]
                )
                AuthAttemptWindow.objects.filter(key__in=expired_keys).delete()

            return response

        return wrapped

    if view is not None:
        return decorate(view)

    return decorate
