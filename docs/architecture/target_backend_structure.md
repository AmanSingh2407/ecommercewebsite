# BCA-1 · Target Backend Structure

> Pragmatic target layout grounded in the actual 21-app Django codebase. Preserves all app labels, historical migrations, and active API namespaces — no unnecessary new apps created solely for aesthetics.

```text
backend/
├── config/                     # settings (base/dev/prod split optional in BCA-4), urls, wsgi, asgi, db_routers
├── core/                       # SHARED_INFRASTRUCTURE: BaseModel, StrictInputSerializer, error helpers, security/
│   └── security/               # crypto, kms, blind_index, file_validation, malware, masking, private_storage (legacy-safe)
├── accounts/                   # Auth, JWT, 2FA OTP, Google OAuth, addresses, account profile picture
├── authorization/              # Custom dynamic RBAC (Role, Permission, RolePermission, UserRoleAssignment, seed_rbac)
├── vendors/                    # Vendor identity, KYC, bank proof, agreements, store profile, notification prefs
│   └── (decompose in BCA-4 only if justified: services/, views/, tests/)
├── warehouses/                 # Encrypted pickup/return warehouses + M11 capability gate
├── catalog/                    # Master products, variants, attributes, pricing, VendorOffer
│   └── (highest decomposition priority: views/ [1,628 LOC], models/ [1,601 LOC], serializers/ [1,455 LOC])
├── inventory/                  # Stock, movements, reservations (legacy + offer-level)
├── cart/                       # Customer/guest carts & wishlists (services.py: 1,427 LOC)
├── checkout/                   # Marketplace checkout sessions & 15m reservations (marketplace_services.py: 1,166 LOC)
├── orders/                     # Parent orders, suborders, invoices, returns, reviews, ReviewImage (60 py files!)
│   └── (highest package candidate: models/, services/, views/, serializers/, permissions/, tests/)
├── payments/                   # Payment ledger, attempts, webhooks, COD, refunds (Razorpay test; future SPA-4 payouts)
├── shipping/                   # Zones, rates, shipments, events (future SPA-14 carrier adapters)
├── promotions/                 # Coupons, redemptions, allocations
├── media_assets/               # Centralized media ledger, storage, processing, access, HTTP streaming helpers
├── reports/                    # Seller analytics (SPA-3) & future platform reports
├── store/                      # StoreConfig (active platform config) + legacy StoreProfile
├── tenants/                    # Retained pending explicit retirement decision
├── customers/                  # Reserved (CRM / segments / tags)
├── content/                    # Reserved (CMS / SEO / banners)
├── notifications/              # Reserved (SPA-13 notification & dispatch engine)
├── integrations/               # Reserved (SPA-14 carrier & third-party adapters)
├── deployment/                 # (BCA-2/BCA-3 move target) Dockerfile, docker-compose.yml, docker/, sql/
├── docs/
│   ├── architecture/           # SPA-*, BCA-* architecture & audit docs
│   └── frontend/               # Active guides & 22 modular Postman collections (archive/ for legacy root files)
├── tests/                      # Cross-app structure tests
├── manage.py
├── requirements.in             # Single dependency source of truth
└── requirements.lock           # Pinned runtime lockfile (replace stale requirements.txt)
```

### Guardrails for Any Package Split (BCA-4)
- Re-export all model classes from `<app>/models/__init__.py` so Django app labels, `apps.get_model()`, and historical migrations remain 100% intact.
- Keep simple apps (`warehouses`, `authorization`, `store`, `reports`, `promotions`) flat — do not force unnecessary subpackages.
- Never rename app labels or delete historical migrations.
