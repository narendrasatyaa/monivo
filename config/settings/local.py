"""Local development settings for Monivo."""
from .base import *  # noqa: F401, F403

DEBUG = env.bool("DJANGO_DEBUG", default=True)

# Avoid manifest requirement in local dev so static edits reflect immediately.
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
