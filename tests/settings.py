import tempfile

from keel_reviews import presets

SECRET_KEY = "test"
USE_TZ = True
TIME_ZONE = "UTC"
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "keel_reviews", "tests",
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
ROOT_URLCONF = "tests.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                                                 "django.contrib.auth.context_processors.auth",
                                                 "django.contrib.messages.context_processors.messages"]}}]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "news@example.com"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
KEEL_WEB = {"antispam": {"min_fill_ms": 0}}
MEDIA_ROOT = tempfile.mkdtemp(prefix="keel-reviews-tests-")
MEDIA_URL = "/media/"
KEEL_REVIEWS = {
    "profiles": {
        "news": {"targets": ["tests.article"]},
        "flat": {"targets": ["tests.article"], "replies": False},
        "story": {**presets.NEWS, "targets": ["tests.article"]},
        "broker": {**presets.BROKER, "targets": ["tests.article"]},
        "prop_firm": {**presets.PROP_FIRM, "targets": ["tests.article"]},
        "product": {**presets.PRODUCT, "targets": ["tests.article"]},
    },
    "brokers": "tests.models.broker_choices",
}
KEEL_REVIEWS["profiles"]["landing"] = {**presets.PRODUCT, "brokers": True, "targets": ["keel_reviews.page"]}
KEEL_REVIEWS["pages"] = {"/tool": {"title": "The Tool", "profile": "landing"}, "/bad": {"title": "Bad", "profile": "news"}}
