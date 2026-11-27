import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parents[2]

debug_value = os.environ.get("DJANGO_DEBUG", "0")
if debug_value not in {"0", "1"}:
    raise ImproperlyConfigured("DJANGO_DEBUG must be 0 or 1.")
DEBUG = debug_value == "1"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY or (not DEBUG and SECRET_KEY.startswith("development-only-")):
    raise ImproperlyConfigured("Provide a private DJANGO_SECRET_KEY.")

ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()
]
if not DEBUG and not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Provide DJANGO_ALLOWED_HOSTS.")

if not os.environ.get("DATABASE_URL"):
    raise ImproperlyConfigured("Provide DATABASE_URL for PostgreSQL.")
database = dj_database_url.config(conn_max_age=0, conn_health_checks=True)
if database["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("DATABASE_URL must use PostgreSQL.")
database["DISABLE_SERVER_SIDE_CURSORS"] = True
DATABASES = {"default": database}

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "accounts",
    "trips",
    "reports",
    "money",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "web" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.assets.asset_context",
            ],
        },
    }
]
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "money:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"
PASSWORD_RESET_TIMEOUT = 15 * 60
PASSWORD_RESET_ORIGIN = os.environ.get(
    "PASSWORD_RESET_ORIGIN", "http://localhost:8000" if DEBUG else ""
).rstrip("/")
reset_origin = urlsplit(PASSWORD_RESET_ORIGIN)
if PASSWORD_RESET_ORIGIN and (
    reset_origin.scheme not in ({"http", "https"} if DEBUG else {"https"})
    or not reset_origin.hostname
    or reset_origin.username is not None
    or reset_origin.password is not None
    or reset_origin.path
    or reset_origin.query
    or reset_origin.fragment
):
    raise ImproperlyConfigured(
        "PASSWORD_RESET_ORIGIN must be a public origin (HTTPS in production)."
    )
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL", "Smart Life Planner <planner@localhost>" if DEBUG else ""
)
SMTP_HOST = os.environ.get("SMTP_HOST", "")
try:
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
except ValueError as exc:
    raise ImproperlyConfigured("SMTP_PORT must be an integer from 1 to 65535.") from exc
if not 1 <= SMTP_PORT <= 65535:
    raise ImproperlyConfigured("SMTP_PORT must be an integer from 1 to 65535.")
MAILERS = {
    "default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}
    if DEBUG
    else {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": SMTP_HOST,
            "port": SMTP_PORT,
            "username": os.environ.get("SMTP_USERNAME", ""),
            "password": os.environ.get("SMTP_PASSWORD", ""),
            "use_tls": True,
            "timeout": 10,
        },
    }
}
PASSWORD_RESET_ENABLED = DEBUG or bool(SMTP_HOST and DEFAULT_FROM_EMAIL and PASSWORD_RESET_ORIGIN)
DATA_UPLOAD_MAX_MEMORY_SIZE = 65536
# Allocation posts 3 fields for each of up to 200 categories plus its own fields.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 650
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Karachi"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.api_errors.exception_handler",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_THROTTLE_RATES": {
        "trip_estimates": "30/min",
        "trip_saves": "30/min",
        "report_generation": "10/min",
        "money_writes": "30/min",
    },
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Smart Life Planner API",
    "DESCRIPTION": "Trip planning first. Operations are added with their delivered features.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "COMPONENT_SPLIT_REQUEST": True,
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "ENUM_NAME_OVERRIDES": {
        "TripCurrencyEnum": ["PKR"],
        "MoneyCurrencyEnum": ["PKR", "USD", "EUR", "GBP", "AED", "SAR"],
    },
}
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
# Vercel sets VERCEL=1, terminates HTTPS and overwrites these headers, so they are trusted there.
# Elsewhere only the direct peer is trusted.
ON_VERCEL = os.environ.get("VERCEL") == "1"
if ON_VERCEL:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CLIENT_IP_META = "HTTP_X_REAL_IP" if ON_VERCEL else "REMOTE_ADDR"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

UNFOLD = {
    "SITE_TITLE": "Smart Life Planner admin",
    "SITE_HEADER": "Smart Life Planner",
    "SITE_SUBHEADER": "Trip catalogue and accounts",
    "SITE_SYMBOL": "travel_explore",
    "SITE_URL": "/trips/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "DASHBOARD_CALLBACK": "config.admin_dashboard.dashboard_callback",
    "STYLES": ["config.assets.admin_styles"],
    # Brand green from assets/scss/_tokens.scss ($primary #1f5a47), as an oklch scale.
    "COLORS": {
        "primary": {
            "50": "oklch(97% .02 165)",
            "100": "oklch(93% .04 165)",
            "200": "oklch(86% .07 165)",
            "300": "oklch(76% .09 165)",
            "400": "oklch(63% .1 165)",
            "500": "oklch(52% .09 165)",
            "600": "oklch(44% .075 165)",
            "700": "oklch(41% .068 165)",
            "800": "oklch(34% .055 165)",
            "900": "oklch(28% .045 165)",
            "950": "oklch(20% .035 165)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Overview",
                "items": [
                    {
                        "title": "Dashboard",
                        "icon": "dashboard",
                        "link": "/admin/",
                    },
                    {"title": "Open the planner", "icon": "open_in_new", "link": "/trips/"},
                    {
                        "title": "Budget defaults",
                        "icon": "category",
                        "link": "/admin/money/categorytemplate/",
                        "permission": lambda request: request.user.has_perm(
                            "money.view_categorytemplate"
                        ),
                    },
                ],
            },
            {
                "title": "Trip catalogue",
                "separator": True,
                "items": [
                    {
                        "title": "Destinations",
                        "icon": "landscape",
                        "link": "/admin/trips/destination/",
                        "permission": lambda request: request.user.has_perm(
                            "trips.view_destination"
                        ),
                    },
                    {
                        "title": "Route prices",
                        "icon": "payments",
                        "link": "/admin/trips/destinationrate/",
                        "permission": lambda request: request.user.has_perm(
                            "trips.view_destinationrate"
                        ),
                    },
                ],
            },
            {
                "title": "People",
                "separator": True,
                "items": [
                    {
                        "title": "Users",
                        "icon": "group",
                        "link": "/admin/accounts/user/",
                        "permission": lambda request: request.user.has_perm("accounts.view_user"),
                    },
                    {
                        "title": "API docs",
                        "icon": "api",
                        "link": "/api/docs/",
                        "permission": lambda request: request.user.is_staff,
                    },
                ],
            },
        ],
    },
}
