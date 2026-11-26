from accounts.rate_limits import limit_auth_attempts
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.views import health, home

urlpatterns = [
    path("", include(([path("", home, name="home")], "core"))),
    path("", include("accounts.urls")),
    path("", include("money.urls")),
    path("trips/", include("trips.urls")),
    path("reports/", include("reports.urls")),
    path("api/v1/", include("trips.api_urls")),
    path("api/v1/", include("reports.api_urls")),
    path("api/v1/", include("money.api_urls")),
    path("health/", health, name="health"),
    path("admin/login/", limit_auth_attempts(admin.site.login)),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
handler400 = "config.api_errors.bad_request"
handler404 = "config.api_errors.not_found"
handler500 = "config.api_errors.server_error"
