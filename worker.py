"""Celery subscriber entry point used by Vercel."""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "bookmyseat.settings")
django.setup()

from bookmyseat.celery import app  # noqa: E402
import movies.tasks  # noqa: E402,F401

__all__ = ["app"]
