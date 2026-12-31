"""Database router isolating the independent ``audit`` connection alias.

Prevents migrations and accidental implicit routing from targeting the
restricted ``ecom_audit_writer`` connection. Callers must explicitly pass
``.using("audit")`` when interacting with the dedicated audit alias.
"""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

AUDIT_DB_ALIAS = "audit"


# Audit Alias Router
class AuditAliasRouter:
    """Blocks migrations on the ``audit`` alias and leaves normal routing explicit."""

    def db_for_read(self, model, **hints):
        return None

    def db_for_write(self, model, **hints):
        return None

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == AUDIT_DB_ALIAS:
            return False
        return None


# Build Audit Database Config
def build_audit_database_config(
    *,
    enabled: bool,
    business_db: dict[str, object],
    audit_user: str,
    audit_password: str,
    audit_name: str = "",
    audit_host: str = "",
    audit_port: str = "",
    conn_max_age: int = 0,
) -> dict[str, object] | None:
    """Validate and construct the independent ``DATABASES['audit']`` entry.

    Returns ``None`` when ``enabled`` is ``False``. Fails closed with
    ``ImproperlyConfigured`` when credentials are missing, match the business
    role, or point at a different PostgreSQL database name.
    """
    if not enabled:
        return None

    user = str(audit_user or "").strip()
    password = str(audit_password or "")
    if not user or not password.strip():
        raise ImproperlyConfigured(
            "AUDIT_DB_USER and AUDIT_DB_PASSWORD are required when AUDIT_DB_ENABLED=True."
        )

    business_name = str(business_db.get("NAME") or "").strip()
    business_user = str(business_db.get("USER") or "").strip()
    business_host = str(business_db.get("HOST") or "localhost").strip()
    business_port = str(business_db.get("PORT") or "5432").strip()

    if user == business_user:
        raise ImproperlyConfigured(
            "AUDIT_DB_USER must be distinct from DB_USER to isolate audit privileges."
        )

    target_name = str(audit_name or business_name).strip()
    if not target_name or target_name != business_name:
        raise ImproperlyConfigured(
            "AUDIT_DB_NAME must match DB_NAME so audit integrity references the same database."
        )

    if not isinstance(conn_max_age, int) or isinstance(conn_max_age, bool) or conn_max_age < 0:
        raise ImproperlyConfigured("AUDIT_DB_CONN_MAX_AGE must be a non-negative integer.")

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": target_name,
        "USER": user,
        "PASSWORD": password,
        "HOST": str(audit_host or business_host).strip(),
        "PORT": str(audit_port or business_port).strip(),
        "ATOMIC_REQUESTS": False,
        "CONN_MAX_AGE": conn_max_age,
        "TEST": {"MIRROR": "default"},
    }
