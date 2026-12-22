"""The demo site: one page per preset profile, with the reference markup a host adapts under its own prefix.

    PYTHONPATH=src:.:../keel-web/src DJANGO_SETTINGS_MODULE=demo.settings python -m demo
"""

import tempfile

from tests.settings import *  # noqa: F401,F403
from tests.settings import INSTALLED_APPS as BASE_APPS, KEEL_REVIEWS as BASE_REVIEWS, TEMPLATES

DEBUG = True
ALLOWED_HOSTS = ["*"]
INSTALLED_APPS = [*BASE_APPS, "django.contrib.staticfiles", "demo"]
ROOT_URLCONF = "demo.urls"
STATIC_URL = "/static/"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": f"{tempfile.mkdtemp()}/demo.sqlite3"}}
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
KEEL_WEB = {"antispam": {"min_fill_ms": 0, "global_limit": (5000, 3600)}}
KEEL_REVIEWS = {**BASE_REVIEWS, "ip_limit": (500, 600), "email_limit": (500, 600)}
