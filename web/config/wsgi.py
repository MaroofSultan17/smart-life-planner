import os
import sys
from pathlib import Path

# Vercel loads this file by path, so make web/ importable ("config", "accounts", ...).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from django.core.wsgi import get_wsgi_application  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()
