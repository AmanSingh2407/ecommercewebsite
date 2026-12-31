# Admin Customer Management APIs (FE-1B)

> **Base Path:** `/api/v1/admin/customers/`  
> **Postman Collection:** [`admin_customers.postman_collection.json`](admin_customers.postman_collection.json)  
> **Feature Gates:** None (always available to authorized unaffiliated RBAC admins).  
> **Cache Header:** `Cache-Control: private, no-store` on all responses.

---

## 1. Authentication, RBAC & Scope Rules

- **Authentication:** `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- **Strict Admin RBAC (no superuser bypass):**
  - Actor must be active (`is_active=True`, `status="active"`).
  - **`is_superuser=True` is denied (`403`).**
  - **Active vendor-affiliated accounts are denied (`403`).**
  - Read endpoints (`list`, `stats`, `retrieve`): require `customers.customer.view`.
  - Write endpoints (`block`, `unblock`): require `customers.customer.manage`.
- **Customer Scope Exclusions:**
  - `is_staff=True`
  - `is_superuser=True`
  - Active `VendorMembership` (`revoked_at IS NULL`)
  - Any effective `UserRoleAssignment` with `role.code != "customer"`
  - Accessing an excluded account ID via detail, block, or unblock returns **`404 customer_not_found`** to prevent identity enumeration.
- **Throttles:** `admin_customers_read` (`60/minute` default), `admin_customers_write` (`20/minute` default).
- **Error Envelope:** `{"error_code": "lower_snake", "detail": "..."}` (standard DRF validation errors for malformed query/body fields).
- **Multi-Currency Warning:** Financial aggregates are grouped strictly by ISO 4217 currency code. **Never sum totals across different currencies.**

---

## 2. Endpoints Overview

| Method | Path | Operation ID | Permission | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/customers/` | `admin_customers_list` | `customers.customer.view` | Paginated, filtered, searchable customer list |
| `GET` | `/api/v1/admin/customers/stats/` | `admin_customers_stats` | `customers.customer.view` | Counts by status & new registrations window |
| `GET` | `/api/v1/admin/customers/{id}/` | `admin_customers_retrieve` | `customers.customer.view` | Profile, order summary & currency-separated payments |
| `POST` | `/api/v1/admin/customers/{id}/block/` | `admin_customers_block` | `customers.customer.manage` | Block account, revoke tokens & audit |
| `POST` | `/api/v1/admin/customers/{id}/unblock/` | `admin_customers_unblock` | `customers.customer.manage` | Unblock `blocked` account only (`409` on `suspended`) |

---

## 3. Endpoint Details

### 3.1 `GET /api/v1/admin/customers/`

**Query Parameters (unknown or repeated parameters return `400`):**
- `page` (int ≥ 1, default `1`)
- `page_size` (int 1–50, default `20`)
- `search` (max 100 chars): case-insensitive match on first name, last name, full name, email, or phone
- `status`: `active` | `inactive` | `suspended` | `blocked` | `deleted`
- `registered_from`, `registered_to`: inclusive `YYYY-MM-DD` dates (`registered_from <= registered_to`)
- `ordering`: `created_at`, `-created_at` (default), `email`, `-email`, `first_name`, `-first_name`, `last_login`, `-last_login`, `status`, `-status`, `order_count`, `-order_count`

**Response `200`:**
```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": 12,
      "first_name": "Asha",
      "last_name": "Verma",
      "full_name": "Asha Verma",
      "email": "asha@example.com",
      "phone": "+919876543210",
      "status": "active",
      "email_verified": true,
      "phone_verified": false,
      "is_active": true,
      "order_count": 3,
      "last_login": "2026-12-20T09:10:00Z",
      "registered_at": "2026-11-01T12:00:00Z"
    }
  ]
}
```

### 3.2 `GET /api/v1/admin/customers/stats/`

**Optional Query Parameters:** `registered_from`, `registered_to` (`YYYY-MM-DD`, inclusive; defaults to the last 30 days).

**Response `200`:**
```json
{
  "total_customers": 120,
  "active_customers": 110,
  "inactive_customers": 3,
  "blocked_customers": 4,
  "suspended_customers": 2,
  "deleted_customers": 1,
  "new_registrations": {
    "date_from": "2026-12-01",
    "date_to": "2026-12-30",
    "count": 18
  }
}
```

### 3.3 `GET /api/v1/admin/customers/{id}/`

Returns profile details, `order_summary` counts by `OrderStatus`, currency-separated `financial_aggregates` from authoritative `Payment` rows (`CAPTURED`, `PARTIALLY_REFUNDED`, `REFUNDED` only — never unpaid/pending orders), up to 5 `recent_orders`, and `last_status_action` from the admin audit log (`LogEntry`).

**Never exposes:** `password`, OTPs, JWT tokens, `last_login_ip`, `failed_login_attempts`, `locked_until`, `is_staff`, or `is_superuser`.

**Response `200`:**
```json
{
  "id": 12,
  "first_name": "Asha",
  "last_name": "Verma",
  "full_name": "Asha Verma",
  "email": "asha@example.com",
  "phone": "+919876543210",
  "status": "active",
  "email_verified": true,
  "phone_verified": false,
  "is_active": true,
  "order_count": 3,
  "last_login": "2026-12-20T09:10:00Z",
  "registered_at": "2026-11-01T12:00:00Z",
  "order_summary": {
    "PENDING": 1,
    "CONFIRMED": 1,
    "PROCESSING": 0,
    "PACKED": 0,
    "SHIPPED": 0,
    "DELIVERED": 1,
    "CANCELLED": 0,
    "EXPIRED": 0
  },
  "financial_aggregates": [
    {
      "currency": "INR",
      "order_count": 2,
      "captured_payment_total": "500.00",
      "refunded_total": "100.00",
      "net_paid_total": "400.00"
    },
    {
      "currency": "USD",
      "order_count": 1,
      "captured_payment_total": "40.00",
      "refunded_total": "0.00",
      "net_paid_total": "40.00"
    }
  ],
  "recent_orders": [
    {
      "id": "b1a7e5c0-0000-4000-8000-000000000001",
      "order_number": "ORD-SAMPLE123",
      "order_scope": "LEGACY",
      "status": "DELIVERED",
      "payment_status": "PARTIALLY_REFUNDED",
      "payment_method": "COD",
      "currency": "INR",
      "grand_total": "500.00",
      "placed_at": "2026-12-18T10:00:00Z"
    }
  ],
  "last_status_action": null,
  "updated_at": "2026-12-20T09:10:00Z"
}
```

### 3.4 `POST /api/v1/admin/customers/{id}/block/`

**Request Body (strict — unknown keys rejected with `400`):**
```json
{
  "reason": "Repeated fraudulent chargeback disputes confirmed."
}
```
- `reason`: required, 5–500 characters (trimmed).
- Allowed transitions: `active` → `blocked`, `inactive` → `blocked`.
- Side effects (atomic with `SELECT ... FOR UPDATE`):
  - Sets `status = "blocked"`.
  - Blacklists all outstanding refresh tokens (`OutstandingToken` → `BlacklistedToken`).
  - Existing access tokens immediately fail with `401 Account unavailable.` via `AccountJWTAuthentication`.
  - Writes structured JSON audit record to `django_admin_log` (`LogEntry`).
  - Preserves all orders, payments, and financial records untouched.
- Rejects: already `blocked` (`409 already_blocked`), `suspended` / `deleted` / self (`409 invalid_status_transition`), out-of-scope staff/admin/vendor (`404 customer_not_found`).
- **Response `200`:** Same shape as Customer Detail plus `"revoked_tokens": <int>`.

### 3.5 `POST /api/v1/admin/customers/{id}/unblock/`

**Request Body (strict — unknown keys rejected with `400`):**
```json
{
  "reason": "Customer identity verified and dispute resolved."
}
```
- `reason`: optional, max 500 characters (trimmed).
- Allowed transition: **`blocked` → `active` only.**
- **Explicit safety rule:** `suspended` accounts return **`409 suspended_cannot_unblock`** and are never unblocked implicitly.
- Accounts with `is_active=False` return `409 account_inactive`.
- Writes structured JSON audit record to `django_admin_log` (`LogEntry`).
- **Response `200`:** Same shape as Customer Detail.
