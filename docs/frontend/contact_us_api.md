# Contact Us & Admin Inquiry Management APIs (FE-1D)

> **Public Endpoint:** `POST /api/v1/contact/`  
> **Admin Base Path:** `/api/v1/admin/contact-messages/`  
> **Postman Collection:** [`contact_us.postman_collection.json`](contact_us.postman_collection.json)  
> **Module:** `content` (distinct from the `notifications` Support Ticket module for authenticated order/vendor/payout disputes).  
> **Email Delivery:** Disabled (`COM_NOTIFICATION_DELIVERY_ENABLED=False` → `notification_status="DISABLED"`).

---

## 1. Endpoints Overview

| Method | Path | Operation ID | Auth / RBAC | Throttle Default |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/contact/` | `public_contact_submit` | Public or Bearer JWT (`AllowAny`) | `5/minute` (`contact_submit`) |
| `GET` | `/api/v1/admin/contact-messages/` | `admin_contact_messages_list` | `content.contact.view` | `60/minute` (`admin_contact_read`) |
| `GET` | `/api/v1/admin/contact-messages/stats/` | `admin_contact_messages_stats` | `content.contact.view` | `60/minute` (`admin_contact_read`) |
| `GET` | `/api/v1/admin/contact-messages/{id}/` | `admin_contact_messages_retrieve` | `content.contact.view` | `60/minute` (`admin_contact_read`) |
| `PATCH` | `/api/v1/admin/contact-messages/{id}/status/` | `admin_contact_messages_update_status` | `content.contact.manage` | `20/minute` (`admin_contact_write`) |

**Strict Admin RBAC:** Unaffiliated non-superuser active admins only (`is_superuser=True` and active vendor-affiliated accounts are denied `403`). Permissions `content.contact.view` and `content.contact.manage` are **not** auto-granted to broad roles.

---

## 2. Public Contact Form (`POST /api/v1/contact/`)

- **No public read endpoints exist** (`GET /api/v1/contact/` returns `405 Method Not Allowed`).
- **Request Body (strict allowlist — unknown fields return `400`):**
  ```json
  {
    "full_name": "Rohan Mehta",
    "email": "rohan@example.com",
    "phone": "+91 98765-43210",
    "subject": "Bulk order inquiry",
    "message": "Hello, I would like to inquire about wholesale availability."
  }
  ```
  - `phone` is optional (`^\+?[0-9][0-9\s\-()]{6,19}$`).
  - `website` is an optional anti-spam honeypot field — **leave hidden/empty**; non-empty values return `400 spam_detected`.
  - CRLF/control characters (email header injection) and HTML/script markup return `400`.
  - Identical `(email, subject, message)` submitted within 10 minutes returns `409 duplicate_submission`.
- **Response `201 Created`:**
  ```json
  {
    "reference_code": "CNT-9F3A1C7E2B",
    "status": "NEW",
    "submitted_at": "2026-12-30T14:50:00Z",
    "notification_queued": false,
    "message": "Your inquiry has been received. Our team will respond soon."
  }
  ```
  *(Does not echo submitted PII or internal UUIDs.)*

---

## 3. Admin Inquiry Management (`/api/v1/admin/contact-messages/`)

### 3.1 `GET /api/v1/admin/contact-messages/`
Query params (unknown or repeated params return `400`):
- `page` (≥ 1, default `1`), `page_size` (1–50, default `20`)
- `search`: case-insensitive match on `reference_code`, `full_name`, `email`, `subject`
- `status`: `NEW` | `IN_PROGRESS` | `RESOLVED` | `CLOSED`
- `date_from`, `date_to`: inclusive `YYYY-MM-DD`
- `ordering`: `created_at`, `-created_at` (default), `updated_at`, `-updated_at`, `status`, `-status`, `reference_code`, `-reference_code`

### 3.2 `GET /api/v1/admin/contact-messages/stats/`
Optional query params: `date_from`, `date_to` (defaults to last 30 days). Returns `total_messages`, `new_messages`, `in_progress_messages`, `resolved_messages`, `closed_messages`, and `period_submissions`.

### 3.3 `GET /api/v1/admin/contact-messages/{id}/`
Returns full inquiry details including `message`, `admin_note`, `submitted_by_id`, and append-only `status_history[]`.

### 3.4 `PATCH /api/v1/admin/contact-messages/{id}/status/`
```json
{
  "status": "IN_PROGRESS",
  "note": "Assigned to onboarding team."
}
```
Allowed transitions:
- `NEW` → `IN_PROGRESS`, `RESOLVED`, `CLOSED`
- `IN_PROGRESS` → `RESOLVED`, `CLOSED`
- `RESOLVED` → `IN_PROGRESS`, `CLOSED`
- `CLOSED` → *(terminal; `409 invalid_status_transition`)*

Every change appends an immutable `ContactMessageStatusHistory` audit record.

---

## 4. Future Notification Integration

`content.contact_services.queue_contact_notification()` checks `settings.COM_NOTIFICATION_DELIVERY_ENABLED` and `settings.COM_NOTIFICATION_PROVIDERS`. Until approved providers are configured, submissions record `notification_status = "DISABLED"` and `notification_queued = false` without sending any external emails or messages.
