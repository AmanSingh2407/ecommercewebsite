# MindManthan / Styla Multi-Vendor E-Commerce Backend

Multi-vendor e-commerce marketplace REST API built with **Django 6.1**, **Django REST Framework**, **PostgreSQL 16**, **JWT authentication**, custom **RBAC**, **Docker**, **Nginx**, and **OpenAPI 3 / Swagger**.

> **Current Development Baseline (2026-12-30):**  
> - **OpenAPI:** `488` paths / `619` unique operations (`0` duplicate operation IDs) in [`backend/schema.yml`](backend/schema.yml)  
> - **Database Migrations:** `96` locally applied (`0` pending), including `payments.0003_payment_refund_integrity_hardening` and `seller_finance.0005_harden_payout_bank_guard`  
> - **RBAC:** `154` permissions, `17` system roles, `219` role-permission mappings  
> - **Feature Flags:** All marketplace, gift card, and financial execution flags default to `False` (development checkpoint — **not production-ready**)

---

## Technology Stack

- **Backend:** Python 3.12, Django, Django REST Framework, Gunicorn, `drf-spectacular`
- **Database:** PostgreSQL 16 (with `CHECK` constraints, partial `UNIQUE` indexes, composite foreign keys, deferred constraint triggers, and immutability triggers)
- **Auth & Security:** SimpleJWT with refresh rotation & blacklisting, custom unaffiliated-admin RBAC, field-level encryption / blind indexing (`core/security/`), private media quarantine (`media_assets/`)
- **Infrastructure:** Docker, Docker Compose, Nginx 1.27

---

## Project Structure

```text
ecommerce-platform/
├── backend/
│   ├── accounts/          # Users (db_table: accounts_user), JWT auth, OTP, profile, addresses
│   ├── authorization/     # Custom RBAC models, services & seed_rbac command
│   ├── cart/              # Legacy & marketplace vendor-offer carts and wishlists
│   ├── catalog/           # Shared master products, variants, categories, brands, pricing, VendorOffer
│   ├── checkout/          # Legacy & persisted marketplace checkout sessions + 15-min reservations
│   ├── config/            # Django settings, test_postgres settings, root URLs, OpenAPI config
│   ├── content/           # Public Contact Us & admin inquiry management
│   ├── core/              # Base models, security utilities (crypto, blind index, AV, storage)
│   ├── customers/         # Admin customer management (list/detail/stats/block/unblock)
│   ├── gift_cards/        # Platform-issued gift cards, ledger, reservations & tender foundation
│   ├── inventory/         # Warehouse- & VendorOffer-scoped stock, movements & reservations
│   ├── media_assets/      # Centralized private/public media metadata, validation & signed access
│   ├── notifications/     # Support tickets, alert templates & vendor/customer preferences
│   ├── orders/            # Legacy & marketplace parent orders, suborders, returns, reviews, draft invoices
│   ├── payments/          # Payments, attempts, webhooks, COD, refunds, composite FKs & reconciliation
│   ├── promotions/        # Coupons, public offer discovery & vendor discount rules
│   ├── reports/           # Seller & platform read-only analytics
│   ├── seller_finance/    # Immutable ledger, balances, draft settlements, payouts & CSV/PDF exports
│   ├── shipping/          # Zones, rates, origin-aware allocation, shipments & tracking
│   ├── store/             # Store profile, currency & pricing configuration
│   ├── tenants/           # Tenant/domain administration
│   ├── vendors/           # Vendor onboarding, KYC, bank verification, store profile & memberships
│   ├── warehouses/        # Vendor warehouse management & lifecycle triggers
│   ├── sql/               # PostgreSQL least-privilege role provisioning templates
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── requirements.in / requirements.lock / requirements.txt
│   └── schema.yml
├── docs/
│   ├── architecture/      # Architecture, DB design, DDL, policy matrices & coding standards
│   ├── frontend/          # API index, integration guides & Postman collections
│   └── testing/           # Payment, refund, finance, security & regression evidence
├── README.md
└── .gitignore
```

---

## Local Docker Setup

Prerequisites: Docker Desktop (Linux containers, Compose v2.24+) and PowerShell. Never commit `.env` or `.env.docker`.

```powershell
Set-Location D:\ecommerce-platform\backend

# Generate backend/.env.docker from backend/.env.docker.example (only once on a fresh clone)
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

# Build, validate and start
docker compose --env-file .env.docker config --quiet
docker compose --env-file .env.docker up --build -d --wait
docker compose --env-file .env.docker exec db pg_isready -U ecom -d ecom
```

### Environment Variables & PostgreSQL

See [`backend/.env.example`](backend/.env.example) and [`backend/.env.docker.example`](backend/.env.docker.example) for all configuration keys (safe placeholders only — zero secrets committed).

- **Inside Compose:** Django connects to `db:5432` (`DB_NAME=ecom`, `DB_USER=ecom`).
- **Host access:** PostgreSQL is exposed on `127.0.0.1:5433` (avoids colliding with local PostgreSQL on `5432`).
- **Migrations & RBAC initialization:**
  ```powershell
  docker compose --env-file .env.docker exec backend python manage.py showmigrations --plan
  docker compose --env-file .env.docker exec backend python manage.py migrate --noinput
  docker compose --env-file .env.docker exec backend python manage.py seed_rbac
  ```

---

## Swagger, OpenAPI & Frontend Integration

| Resource | Local URL |
|---|---|
| API Base | `http://localhost:8000/api/v1/` |
| Swagger UI | `http://localhost:8000/api/docs/` |
| ReDoc | `http://localhost:8000/api/redoc/` |
| Live OpenAPI Schema | `http://localhost:8000/api/schema/` |
| Django Admin | `http://localhost:8000/admin/` |

Start with [`docs/frontend/api_index.md`](docs/frontend/api_index.md) for all Seller Panel, Super Admin Panel, Finance (`Seller_Finance` & `Admin_Finance`), Gift Card, Public Offers, Contact Us, Admin Customers, and Support Ticket guides and Postman collections.

---

## Authentication & RBAC

- **Auth model:** `AUTH_USER_MODEL = "accounts.User"` (`db_table = "accounts_user"`).
- **JWT:** `POST /api/v1/accounts/login/` returns short-lived access + rotating refresh tokens. Send `Authorization: Bearer <access_token>`.
- **Seller APIs (`/api/v1/vendor/*`, `/api/v1/vendors/*`):** Require active `VendorMembership` (`OWNER` for operational endpoints). Cross-vendor resource IDs return masked `404`.
- **Marketplace Admin APIs (`/api/v1/admin/*`):** Require dedicated **unaffiliated** RBAC accounts holding the exact permission code (`is_superuser=True` and active vendor-affiliated users are denied `403`).

---

## Testing (PostgreSQL 16)

PostgreSQL 16 is the authoritative test database because several modules enforce PL/pgSQL triggers, composite foreign keys, partial unique indexes, and deferred constraint triggers.

```powershell
# System and migration checks
python manage.py check
python manage.py makemigrations --check --dry-run

# Targeted PostgreSQL 16 suites (using config.settings_test_postgres)
python manage.py test payments.tests_pay_fix_1_postgres payments.tests payments.tests_marketplace_refunds payments.test_refunds payments.test_settlement --settings=config.settings_test_postgres
python manage.py test seller_finance.tests seller_finance.tests_fin2 seller_finance.tests_postgres seller_finance.tests_fin2_postgres --settings=config.settings_test_postgres
```

*(Note: `media_assets.0002_postgresql_integrity` contains PostgreSQL-only DDL, so SQLite test setup is unsupported for the full schema.)*

---

## Feature Flags & Known Limitations

All execution flags default to `False` in `backend/config/settings.py`:

- **Rollout gates:** `MARKETPLACE_PUBLIC_CATALOG_ENABLED`, `MARKETPLACE_CART_ENABLED`, `MARKETPLACE_CHECKOUT_ENABLED`, `MARKETPLACE_ORDERS_ENABLED`, `MARKETPLACE_PAYMENTS_ENABLED`, `MARKETPLACE_SHIPPING_ENABLED`, `MARKETPLACE_FULFILLMENT_ENABLED`, `MARKETPLACE_PROMOTIONS_ENABLED`, `MARKETPLACE_REVIEWS_ENABLED`, `MARKETPLACE_RETURNS_ENABLED`, `MARKETPLACE_GST_ENABLED`, `MARKETPLACE_INVOICES_ENABLED`.
- **Payment execution:** `PAYMENTS_ONLINE_ENABLED=False`, `PAYMENTS_REFUNDS_ENABLED=False` (`PAYMENTS_VERIFICATION_ENABLED=True` for read-only verification).
- **Gift cards:** `GIFT_CARDS_ENABLED=False`, `GIFT_CARD_LIVE_PURCHASE_ENABLED=False`, `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False`.
- **Seller finance:** `SELLER_FINANCE_INTERNAL_POSTING_ENABLED=False`; `20` read-only endpoints return `payable_available=false`.
- **Pending external/policy dependencies:**
  - Commission engine (`C01`–`C11`), TCS/TDS & automatic ledger postings (`F01`–`F11`, `T01`–`T05`), settlement eligibility (`S01`–`S08`), and payout execution (`P01`–`P09`).
  - Production object storage (S3), active malware scanner, courier tracking webhooks, statutory GST invoice issuance, and `COM-1` email/SMS/WhatsApp provider credentials.
  - Remote production deployment requires explicit approval, release configuration, and external secrets.

---

## Useful Docker Operations

```powershell
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker logs --tail 80 backend db nginx
docker compose --env-file .env.docker stop
docker compose --env-file .env.docker start
docker compose --env-file .env.docker down    # preserves named volumes (avoid down -v)
```
