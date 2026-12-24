# MindManthan backend · development checkpoint

Use the private `develop` branch for frontend integration. **Keep online checkout and refund execution disabled** pending financial hardening and testing. Use local COD orders and synthetic data. Never connect this stack to production. The API is still under development.

## Fresh Windows setup

Install Git, PowerShell and Docker Desktop with Linux containers and Compose v2.24 or newer. Start Docker Desktop and authenticate to GitHub with an account that can read this repository. Docker supplies Python 3.12, Django, Gunicorn, PostgreSQL 16 and Nginx. No host Python or PostgreSQL installation is required.

Run in an empty parent directory. Use a fresh Docker host or check that ports 8000 and 5433 and the fixed container names `ecom_db`, `ecom_backend` and `ecom_nginx` are free. Stop here if they belong to another stack. Use a clean shell without exported Compose or application overrides.

```powershell
git clone --branch develop --single-branch https://github.com/princehk0101/ecommerce-platform.git
Set-Location ecommerce-platform/backend
docker version
docker compose version
docker ps -a --format "{{.Names}}"
docker volume ls --filter name=mindmanthan_frontend
```

The commands below use the project name `mindmanthan_frontend` throughout. If that volume listing contains data, choose a new project name throughout before continuing. The first startup automatically migrates its database.

### Create a private local environment once

Run this block only in a new clone. It generates three independent secrets without printing them. Keep the ignored file private. Preserve its database password across starts.

```powershell
if (Test-Path -LiteralPath .env.docker) { throw 'Existing .env.docker found. Keep it intact.' }
$template = Get-Content -Raw -LiteralPath .env.docker.example
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try {
    foreach ($key in 'DOCKER_SECRET_KEY','DOCKER_DB_PASSWORD','CHECKOUT_QUOTE_SIGNING_KEY') {
        $bytes = New-Object byte[] 48
        $rng.GetBytes($bytes)
        $value = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_')
        $template = $template -replace "(?m)^$key=(?=\r?$)", "$key=$value"
    }
    [IO.File]::WriteAllText((Join-Path $PWD '.env.docker'), $template, [Text.UTF8Encoding]::new($false))
} finally { $rng.Dispose() }
```

Leave Razorpay fields empty, `PAYMENTS_ONLINE_ENABLED=False` and `PAYMENTS_REFUNDS_ENABLED=False`. The checkout key signs quotes for 300 seconds by default. Keep it stable. The database and user default to `ecom`. Django connects to `db:5432` inside Compose. Host database tools use `127.0.0.1:5433`. The template binds HTTP to loopback.

### Build and verify

```powershell
docker compose -p mindmanthan_frontend --env-file .env.docker config --quiet
docker compose -p mindmanthan_frontend --env-file .env.docker up --build -d --wait
docker compose -p mindmanthan_frontend --env-file .env.docker ps
docker compose -p mindmanthan_frontend --env-file .env.docker exec db pg_isready -U ecom -d ecom
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py check
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py migrate --check
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/schema/).StatusCode
```

Expect healthy database and backend services, running Nginx and HTTP 200. The entrypoint waits for PostgreSQL, then runs migrations and collects static files by default. To review migrations first, set `RUN_MIGRATIONS=false` before startup and run the following only on the new development database.

```powershell
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py migrate --plan
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py migrate --noinput
```

### Initialize the new development database

```powershell
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py createsuperuser
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py seed_rbac
Invoke-RestMethod http://127.0.0.1:8000/api/v1/store/public/
```

Use a unique local admin email and password. Seeding creates system roles and permission definitions. Payment permissions require explicit assignments for ordinary staff. The first store bootstrap request initializes the profile and configuration with INR, Asia/Kolkata and single-vendor defaults. Review `/api/v1/store/profile/` and `/api/v1/store/config/` with an admin JWT. Keep COD enabled in delivery configuration.

For a separate local customer without SMTP, run the following once on the fresh database. Enter a unique development password at the hidden prompt.

```powershell
docker compose -p mindmanthan_frontend --env-file .env.docker exec backend python manage.py shell -c "from accounts.models import User; from getpass import getpass; User.objects.create_user(email='shopper@example.invalid', first_name='Shopper', email_verified=True, password=getpass())"
```

The database starts without demo merchandise. Use the admin APIs in Swagger or Postman to create tax and catalog data, a published product with an active INR price, available inventory, a matching shipping zone and rule, and an active COD-eligible method and rate. Add an owned shipping address as the customer. Use separate customer and staff sessions.

## Frontend handoff

| Resource | Local URL |
|---|---|
| API | http://127.0.0.1:8000/api/v1/ |
| Swagger | http://127.0.0.1:8000/api/docs/ |
| ReDoc | http://127.0.0.1:8000/api/redoc/ |
| OpenAPI | http://127.0.0.1:8000/api/schema/ |
| Django admin | http://127.0.0.1:8000/admin/ |

Follow the [frontend integration guide](backend/FRONTEND_INTEGRATION.md) for JWT, guest carts, proxying, media, checkout, COD and payment limitations. Import the [collection](backend/MindManthan_Full_API_Postman_Collection.json) and a private copy of the [example environment](backend/MindManthan_Local.postman_environment.example.json). The [OpenAPI export](backend/schema.yml) contains 231 operations on 146 paths. The collection contains additional request variants. Send individual requests only.

## Troubleshooting and shutdown

- Docker connection errors usually mean the Linux engine is unavailable. Check `docker version` for a server section.
- Inspect startup locally with `docker compose -p mindmanthan_frontend --env-file .env.docker logs --tail 80 backend db nginx`. Redact sensitive data before sharing. Use `config --quiet` to avoid printing resolved secrets.
- For occupied ports change `DOCKER_HTTP_PORT` or `DOCKER_DB_PORT` before first startup. Update the frontend proxy, trusted origins and Postman base URL to match. Never reuse an unrelated database volume.
- A database authentication failure after changing the environment may indicate an existing volume with its original password. Restore your original private configuration. Avoid deleting volumes.
- A preview returning 503 can indicate a missing independent checkout signing key. For 409 reconfirmation, obtain a new preview and ask the shopper to confirm again.
- Use `docker compose -p mindmanthan_frontend --env-file .env.docker stop` to pause this stack and `docker compose -p mindmanthan_frontend --env-file .env.docker start` to resume it. Use `docker compose -p mindmanthan_frontend --env-file .env.docker down` to remove its containers and network while retaining named volumes. Avoid `down -v`.
