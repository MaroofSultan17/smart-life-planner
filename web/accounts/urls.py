from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts.views import AccountLoginView, AccountPasswordChangeView, SettingsView, SignupView

app_name = "accounts"
urlpatterns = [
    path("signup/", SignupView.as_view(), name="signup"),
    path("login/", AccountLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("settings/", SettingsView.as_view(), name="settings"),
    path("settings/password/", AccountPasswordChangeView.as_view(), name="password_change"),
]
