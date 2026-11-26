from django.contrib.auth.views import LogoutView, PasswordResetCompleteView, PasswordResetDoneView
from django.urls import path

from accounts.views import (
    AccountLoginView,
    AccountPasswordChangeView,
    AccountPasswordResetConfirmView,
    AccountPasswordResetView,
    SettingsView,
    SignupView,
)

app_name = "accounts"
urlpatterns = [
    path("signup/", SignupView.as_view(), name="signup"),
    path("login/", AccountLoginView.as_view(), name="login"),
    path("forgot-password/", AccountPasswordResetView.as_view(), name="password_reset"),
    path(
        "forgot-password/sent/",
        PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "reset-password/<uidb64>/<token>/",
        AccountPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "reset-password/complete/",
        PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("settings/", SettingsView.as_view(), name="settings"),
    path("settings/password/", AccountPasswordChangeView.as_view(), name="password_change"),
]
