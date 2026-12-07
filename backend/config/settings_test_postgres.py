"""
Opt-in PostgreSQL test configuration for MindManthan Universal E-Commerce Backend.

Usage:
    python manage.py test catalog.tests_postgres inventory.tests_postgres --settings=config.settings_test_postgres

Safety guarantees:
- Keeps SQLite (:memory:) as the default test backend in config/settings.py.
- Refuses to load unless 'test' is in sys.argv.
- Forces Django to create and tear down the separate ephemeral 'test_ecommerce_db'
  database, never writing to or dropping the main 'ecommerce_db' database.
"""

import sys

from config.settings import *  # noqa: F403,F401
from config.settings import env

if "test" not in sys.argv:
    raise RuntimeError(
        "config.settings_test_postgres may only be used during Django test runs ('test' in sys.argv)."
    )

_MAIN_DB_NAME = env("DB_NAME")
_TEST_DB_NAME = "test_ecommerce_db"

if not _TEST_DB_NAME or _TEST_DB_NAME == _MAIN_DB_NAME:
    raise RuntimeError(
        f"Safety abort: PostgreSQL test database ({_TEST_DB_NAME!r}) must differ from DB_NAME ({_MAIN_DB_NAME!r})."
    )

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _MAIN_DB_NAME,
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
        "TEST": {
            "NAME": _TEST_DB_NAME,
        },
    }
}
