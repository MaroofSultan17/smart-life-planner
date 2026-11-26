from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.generic import CreateView, TemplateView

from accounts.forms import AccountPasswordChangeForm, LoginForm, SignupForm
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

        return redirect("trips:trip_list")


@method_decorator(limit_auth_attempts, name="dispatch")
class AccountLoginView(LoginView):
    authentication_form = LoginForm
    template_name = "accounts/login.html"


@method_decorator(never_cache, name="dispatch")
class AccountPasswordChangeView(PasswordChangeView):
    form_class = AccountPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:settings")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Your password has been changed.")

        return response


@method_decorator([login_required, require_GET, never_cache], name="dispatch")
class SettingsView(TemplateView):
    template_name = "accounts/settings.html"
