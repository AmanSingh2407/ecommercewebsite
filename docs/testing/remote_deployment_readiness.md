# FE-DEPLOY-2 — Remote Deployment Readiness Report

**Date:** 2026-12-30  
**Status:** **NOT READY TO DEPLOY — BLOCKED ON REMOTE TARGET, CREDENTIALS & GIT SYNC**  
**Mode:** Read-only readiness review. Zero remote modifications, zero deployments, zero Git commits/pushes.

---

## 1. Remote Configuration Inspection Findings

| Check | Verified Finding |
| --- | --- |
| **Remote Deployment Configs** | **None found in workspace.** No `.github/workflows/`, `render.yaml`, `railway.json`, `Procfile`, Terraform, Kubernetes, or production TLS Nginx config exists under `D:\ecommerce-platform`. |
| **Git Remote & HEAD** | `origin https://github.com/princehk0101/ecommerce-platform.git`, HEAD at **`6cb6a7e`** (*"feat: publish frontend development checkpoint with COD checkout, payment APIs and Docker setup"*). |
| **Uncommitted Local State** | **`272`** modified/untracked files exist locally on top of `6cb6a7e` (includes MV-1F, SPA, COM-1, FIN, FE-1B, FE-1C, FE-1D, FE-1F). |
| **Current Remote Backend Version & URL** | **UNKNOWN (Blocked)** — no remote API base URL, SSH host, or cloud/registry credentials were provided or found in the repository. |
| **Remote vs. Latest OpenAPI (`488` paths / `619` ops)** | **Cannot compare yet** — requires remote API base URL (run `backend/scripts/smoke_test_endpoints.py --base-url <REMOTE_URL>` once supplied). |

Local verified baseline (from [docker_sync_verification.md](docker_sync_verification.md)):
- Image: `backend-backend:latest` (`sha256:162f7681e58947c8720d83bb7198b536548396f1718ecb4762131dfc031f6124`)
- Local URL: `http://localhost:8000` (`ecom_backend` healthy, `ecom_db` healthy, `ecom_nginx` up)
- Schema: **`488` paths / `619` unique operations** (`0` warnings, `0` duplicates)
- Migrations: **`94` applied** (`0` pending locally)
- RBAC: **`154` permissions**, `16` system roles (`209` system mappings)

---

## 2. Migration, Environment & RBAC Review

### Pending Migrations (Remote)
- **If remote is at `FE-DEPLOY-1` (`90` migrations):** exactly **`4`** pending migrations:
  1. `content.0001_initial`
  2. `gift_cards.0001_initial`
  3. `gift_cards.0002_tender_allocation`
  4. `promotions.0002_public_offer_discovery`
- **If remote is still at Git commit `6cb6a7e` (`~48` migrations):** up to **`46`** pending migrations (all MV-1F, SPA, COM-1, FIN, FE-1D, FE-1F, FE-1C migrations). **Inspect `python manage.py showmigrations --plan` against the remote DB before applying.**

### Required Environment Variables (`backend/config/settings.py`)
- **Mandatory in production (`APP_ENV=production`):**
  - `DEBUG=False`
  - `SECRET_KEY` (length `>= 50`, `>= 5` unique chars, not `django-insecure-*`)
  - `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
  - `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (exact remote HTTPS domain)
  - `TRUST_NGINX_PROXY=true` (when behind TLS reverse proxy)
  - `CACHE_URL` (Redis — required before running Gunicorn with `> 1` worker; `entrypoint.sh` forces `WEB_CONCURRENCY=1` if unset)
- **Feature Flags (KEEP ALL `False` ON DEPLOY):**
  - All 11 `MARKETPLACE_*_ENABLED=False`
  - `GIFT_CARDS_ENABLED=False`
  - `GIFT_CARD_LIVE_PURCHASE_ENABLED=False`
  - `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False`
  - `COM_NOTIFICATION_DELIVERY_ENABLED=False`
- **Gift Card Security Key (when/if `GIFT_CARDS_ENABLED` is later enabled):**
  - `GIFT_CARD_LOOKUP_KEYS` (distinct from `BLIND_INDEX_KEYS` / `SECRET_KEY`; format `<int_ver>:<base64_32B_key>`)
  - `GIFT_CARD_LOOKUP_ACTIVE_VERSION=1`

### RBAC Permissions (`154` total)
- `python manage.py seed_rbac` is idempotent and **preserves custom roles/grants** (verified twice in FE-1G).
- **5 newly added sensitive permissions (NOT auto-granted to existing roles):**
  - `content.contact.view`, `content.contact.manage`
  - `gift_cards.card.view`, `gift_cards.card.manage`, `gift_cards.reconciliation.view`
- Pre-existing `customers.customer.view` / `customers.customer.manage` are already seeded.

---

## 3. Production Hardening Gaps Identified in Repo

1. **`backend/docker/nginx.conf`:** HTTP port `80` only (`server_name _;`, no TLS/HSTS, serves `/media/` directly without private-storage auth). Requires external TLS termination or updated production Nginx config before internet exposure.
2. **`backend/docker-compose.yml`:** Defaults `APP_ENV=development` and `RUN_MIGRATIONS=true`. Set **`RUN_MIGRATIONS=false`** in remote runtime containers so migrations only run deliberately *after* a verified backup.
3. **Uncommitted Codebase:** Remote pull-based deployment cannot deploy the latest `488/619` backend until approved changes are committed/pushed to a release branch or an immutable built image is pushed to a private registry.
4. **In-Process Cache / Single Worker:** Without `CACHE_URL` (Redis), throttling & OTP state remain per-process (`WEB_CONCURRENCY=1`).

---

## 4. Backup, Deployment & Rollback Runbook (For Execution Only After Approval)

1. **Pre-Flight Backup (Before Any Change):**
   - Record remote `git rev-parse HEAD`, running image digest, `showmigrations --plan`, DB row counts, and custom RBAC roles/grants.
   - `pg_dump -U <DB_USER> -d <DB_NAME> -Fc > ecom_db_pre_fe_deploy_2_$(date +%Y%m%d_%H%M).dump`
   - Verify with `pg_restore --list <dump> | wc -l` and copy backup off-host.
2. **Rollback Image Tag:**
   - `docker tag <current-remote-image> backend-backend:rollback-pre-fe-deploy-2`
3. **Deploy New Image (`RUN_MIGRATIONS=false`):**
   - Pull/load approved `backend-backend:latest` image (built from committed release tag/SHA).
   - Run `python manage.py showmigrations --plan` and verify exact expected pending migrations.
   - Run `python manage.py migrate --noinput`.
   - Run `python manage.py seed_rbac` twice (confirm identical counts & all custom grants preserved).
   - Start/swap backend container (`APP_ENV=production`, `DEBUG=False`, all feature flags `False`).
   - Verify backend healthcheck (`healthy`) and reload reverse proxy.
4. **Post-Deploy Verification:**
   - Run `python backend/scripts/smoke_test_endpoints.py --base-url https://<REMOTE_HOST> --schema backend/schema.yml`
   - Confirm **`488` paths / `619` ops**, `0` missing/extra ops, **`29/29`** JSON smoke matches, zero HTTP 500s, and unchanged existing data counts.
5. **Rollback Procedure (If Any Check Fails):**
   - Re-point backend container to `backend-backend:rollback-pre-fe-deploy-2` and restart.
   - **If schema mismatch breaks rollback** (rare — all 4 FE-1G migrations are additive): restore `ecom_db_pre_fe_deploy_2_*.dump` via `pg_restore --clean --if-exists`.

---

## 5. Deployment Blockers & Required Inputs / Credentials

To proceed with **actual** remote deployment (explicit approval required), provide:
1. **Remote API base URL** (e.g., `https://api.<domain>`) and **target server / hosting platform** (VPS/EC2/Render/Railway/etc.).
2. **Access credentials** (SSH host/key or container registry push/pull credentials + deploy secret manager access — never paste secrets into chat/Git).
3. **Approval for release commit/tag** (currently `272` uncommitted workspace files above `6cb6a7e`).
4. **Production env confirmation:** `SECRET_KEY` (≥50 chars), `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `CACHE_URL` (Redis), TLS termination config, and confirmation to keep all marketplace/gift-card/notification feature flags `False`.
5. **Written go-ahead** confirming maintenance window and execution of backup → migrate → `seed_rbac` → restart.
