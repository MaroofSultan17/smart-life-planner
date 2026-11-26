from django.conf import settings
from django.templatetags.static import static


def asset_version():
    """Changes whenever the asset build runs, so browsers never keep stale CSS/JS."""
    try:
        return int((settings.BASE_DIR / "static" / "build" / "app.css").stat().st_mtime)
    except OSError:
        return 0


def versioned(path):
    return f"{static(path)}?v={asset_version()}"


def asset_context(request):
    return {"asset_version": asset_version()}


def admin_styles(request):
    return versioned("build/admin.css")
