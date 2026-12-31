"""Run Django tests on a disposable local PostgreSQL cluster.

From backend, run python run_postgres_tests.py [app_or_test_label ...].
Requires initdb and pg_ctl on PATH and an unprivileged OS account.
"""

import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory


# Main
def main():
    os.chdir(Path(__file__).resolve().parent)
    labels = sys.argv[1:]
    if any(label.startswith("-") for label in labels):
        raise SystemExit("Only Django test labels are accepted.")
    sys.argv = ["manage.py", "test", *labels, "--noinput"]
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    from config import settings
    from django.core.management import execute_from_command_line

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    password = secrets.token_urlsafe(32)
    user = "mm_tests_" + secrets.token_hex(6)
    with TemporaryDirectory(prefix="mindmanthan_pg_") as tmp:
        data = str(Path(tmp) / "cluster")
        pwfile = Path(tmp) / "password"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run(
            ["initdb", "-D", data, "-U", user, "--auth=scram-sha-256",
             f"--pwfile={pwfile}", "--encoding=UTF8", "--no-locale"],
            check=True, stdout=subprocess.DEVNULL,
        )
        pwfile.unlink()
        ctl = ["pg_ctl", "-D", data, "-w"]
        subprocess.run(
            [*ctl, "-l", str(Path(tmp) / "postgres.log"),
             "-o", f"-h 127.0.0.1 -p {port}", "start"], check=True,
        )
        try:
            settings.DATABASES = {"default": {
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "127.0.0.1", "PORT": port,
                "USER": user, "PASSWORD": password,
                "NAME": "postgres", "TEST": {"NAME": "test_mindmanthan"},
            }}
            execute_from_command_line(sys.argv)
        finally:
            subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


if __name__ == "__main__":
    main()
