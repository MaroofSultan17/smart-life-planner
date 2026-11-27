from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetView,
)
from django.db import IntegrityError, InterfaceError, OperationalError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.generic import CreateView, FormView

from accounts.forms import (
    AccountPasswordChangeForm,
    AccountPasswordResetForm,
    AccountSetPasswordForm,
    CurrencyPreferenceForm,
    LoginForm,
    SignupForm,
)
from accounts.models import User
from accounts.rate_limits import limit_auth_attempts


@method_decorator(limit_auth_attempts(signup=True), name="dispatch")
class SignupView(CreateView):
    form_class = SignupForm
    template_name = "accounts/signup.html"

    def form_valid(self, form):
        try:
            with transaction.atomic():
                self.object = form.save()
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if constraint not in {
                "accounts_user_email_key",
                "accounts_user_email_case_insensitive",
            }:
                raise
            form.add_error("email", "An account with this email already exists.")
            return self.form_invalid(form)
        login(self.request, self.object)

        return redirect(settings.LOGIN_REDIRECT_URL)


@method_decorator(limit_auth_attempts, name="dispatch")
class AccountLoginView(LoginView):
    authentication_form = LoginForm
    template_name = "accounts/login.html"


@method_decorator(limit_auth_attempts(password_reset=True), name="dispatch")
class AccountPasswordResetView(PasswordResetView):
    form_class = AccountPasswordResetForm
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/email/password_reset.txt"
    html_email_template_name = "accounts/email/password_reset.html"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def form_valid(self, form):
        if not settings.PASSWORD_RESET_ENABLED:
            return render(self.request, "accounts/password_reset_unavailable.html", status=503)
        self.extra_email_context = {"reset_origin": settings.PASSWORD_RESET_ORIGIN}
        return super().form_valid(form)


@method_decorator(transaction.atomic, name="dispatch")
class AccountPasswordResetConfirmView(PasswordResetConfirmView):
    form_class = AccountSetPasswordForm
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user is None:
            return None
        # Lock before Django checks the token so concurrent submissions cannot reuse it.
        users = User.objects.filter(pk=user.pk, is_active=True)
        if self.request.method == "POST":
            users = users.select_for_update()
        return users.first()


@method_decorator(never_cache, name="dispatch")
class AccountPasswordChangeView(PasswordChangeView):
    form_class = AccountPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:settings")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Your password has been changed.")

        return response


@method_decorator(
    [login_required, require_http_methods(["GET", "POST"]), never_cache], name="dispatch"
)
class SettingsView(FormView):
    template_name = "accounts/settings.html"
    form_class = CurrencyPreferenceForm
    success_url = reverse_lazy("accounts:settings")

    def get_initial(self):
        return {"preferred_currency": self.request.user.preferred_currency}

    def form_valid(self, form):
        try:
            User.objects.filter(pk=self.request.user.pk).update(**form.cleaned_data)
        except OperationalError, InterfaceError:
            form.add_error(None, "Currency could not be saved. Reload and try again.")
            return self.render_to_response(self.get_context_data(form=form), status=503)
        messages.success(self.request, "Currency preference saved. Existing records are unchanged.")
        return super().form_valid(form)

    def form_invalid(self, form):
        return self.render_to_response(self.get_context_data(form=form), status=422)
