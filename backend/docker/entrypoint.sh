#!/bin/sh
set -e

echo "Waiting for PostgreSQL at ${DB_HOST:-db}:${DB_PORT:-5432}..."
python - <<'PY'
import os
import sys
import time
import psycopg

host = os.environ.get("DB_HOST", "db")
port = int(os.environ.get("DB_PORT", "5432"))
user = os.environ.get("DB_USER", "ecom")
password = os.environ["DB_PASSWORD"]
dbname = os.environ.get("DB_NAME", "ecom")

for attempt in range(1, 31):
    try:
        with psycopg.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname=dbname,
            connect_timeout=3,
        ):
            print("PostgreSQL is ready.")
            sys.exit(0)
    except Exception as exc:
        print(f"DB wait attempt {attempt}/30 failed ({type(exc).__name__})")
        time.sleep(2)

print("Timed out waiting for PostgreSQL.", file=sys.stderr)
sys.exit(1)
PY

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "Applying database migrations..."
    python manage.py migrate --noinput
fi

if [ "${RUN_COLLECTSTATIC:-true}" = "true" ]; then
    echo "Collecting static files..."
    python manage.py collectstatic --noinput
fi

# Gunicorn defaults to one worker. Never split in-process OTP state across workers.
if [ -z "$CACHE_URL" ]; then
    export WEB_CONCURRENCY=1
fi
exec "$@"
