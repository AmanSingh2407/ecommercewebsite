# Support Tickets & Transactional Notifications API (COM-1 / Module 11)

> **Status:** Implemented in `notifications/` (schema, services, APIs, provider adapters, RBAC, Postman, OpenAPI).  
> **Delivery Gate:** `COM_NOTIFICATION_DELIVERY_ENABLED = False` by default — **zero external emails, SMS, or WhatsApp messages are sent** until approved credentials and templates are configured.  
> **Attachment Gate:** Ticket attachments reuse `media_assets` (`MediaPurpose.SUPPORT_ATTACHMENT`); uploads fail closed (`503`) while malware scanning is disabled.  
> **Optional AI Chatbot:** Intentionally skipped per Module 11 specification.

---

## 1. Support Ticket REST APIs (23 Operations)

Postman collection: [`support_tickets.postman_collection.json`](support_tickets.postman_collection.json)  
OpenAPI tag: **`Support Tickets`** (`backend/schema.yml`)

### Common Security & Envelope Rules
- **Authentication:** `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- **Response Headers:** `Cache-Control: private, no-store`.
- **Throttling:** `support_read` (`60/minute`), `support_write` (`15/minute`).
- **Strict Input Allowlists:** Unknown fields and duplicate query parameters return `400`.
- **Owner Isolation:** Customers and vendor `OWNER`s receive masked `404` on foreign tickets.
- **Admin RBAC (no superuser bypass; vendor-affiliated accounts denied):**
  - `support.ticket.view` — list, retrieve, messages
  - `support.ticket.reply` — post admin reply (`admin_reply=true`)
  - `support.ticket.manage` — change ticket status
  - `support.attachment.view` — list & download attachments

### Categories & Status Transitions
- **Categories:** `ORDER`, `PAYMENT`, `RETURN`, `PAYOUT`, `LISTING`, `OTHER`
- **Status (strictly forward, admin-only):** `OPEN` → `IN_PROGRESS` → `RESOLVED` → `CLOSED`
- Messages and attachment uploads are accepted only while status is `OPEN` or `IN_PROGRESS`.

### Endpoints

#### Customer (`/api/v1/support/tickets/`) — 8 Operations
| Method | Path | Operation ID | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/support/tickets/` | `customer_support_list` | Filters: `status`, `category`, `page`, `page_size` (max 50) |
| `POST` | `/api/v1/support/tickets/` | `customer_support_create` | Body: `{category, subject (<=160), body (<=6000)}` → `201` |
| `GET` | `/api/v1/support/tickets/{ticket_id}/` | `customer_support_retrieve` | Own ticket only (`404` otherwise) |
| `GET` | `/api/v1/support/tickets/{ticket_id}/messages/` | `customer_support_messages` | Paginated thread (`created_at`, `id`) |
| `POST` | `/api/v1/support/tickets/{ticket_id}/messages/` | `customer_support_post_reply` | Body: `{body}` (`OPEN`/`IN_PROGRESS` only) → `201` |
| `GET` | `/api/v1/support/tickets/{ticket_id}/attachments/` | `customer_support_attachments` | Paginated metadata (`media_type`, `byte_size`) |
| `POST` | `/api/v1/support/tickets/{ticket_id}/attachments/` | `customer_support_upload` | `multipart/form-data` field `file` (`application/pdf`, `image/jpeg`, `image/png`); `503` if scanner disabled |
| `GET` | `/api/v1/support/tickets/{ticket_id}/attachments/{attachment_id}/download/` | `customer_support_download` | Private streaming attachment (`application/pdf`, `image/jpeg`, `image/png`) |

#### Vendor OWNER (`/api/v1/vendor/support/tickets/`) — 8 Operations
Identical shapes and methods to Customer under `/api/v1/vendor/support/tickets/`, scoped to the active vendor `OWNER`'s `vendor_id` (operation IDs: `vendor_support_list`, `vendor_support_create`, `vendor_support_retrieve`, `vendor_support_messages`, `vendor_support_post_reply`, `vendor_support_attachments`, `vendor_support_upload`, `vendor_support_download`).

#### Admin (`/api/v1/admin/support/tickets/`) — 7 Operations
| Method | Path | Operation ID | Required Permission |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/support/tickets/` | `admin_support_list` | `support.ticket.view` (includes `customer_id`, `vendor_id`) |
| `GET` | `/api/v1/admin/support/tickets/{ticket_id}/` | `admin_support_retrieve` | `support.ticket.view` |
| `GET` | `/api/v1/admin/support/tickets/{ticket_id}/messages/` | `admin_support_messages` | `support.ticket.view` |
| `POST` | `/api/v1/admin/support/tickets/{ticket_id}/messages/` | `admin_support_post_reply` | `support.ticket.reply` (`admin_reply=true`) |
| `GET` | `/api/v1/admin/support/tickets/{ticket_id}/attachments/` | `admin_support_attachments` | `support.attachment.view` |
| `GET` | `/api/v1/admin/support/tickets/{ticket_id}/attachments/{attachment_id}/download/` | `admin_support_download` | `support.attachment.view` |
| `POST` | `/api/v1/admin/support/tickets/{ticket_id}/status/` | `admin_support_status` | `support.ticket.manage` — Body: `{target}` (`OPEN→IN_PROGRESS→RESOLVED→CLOSED`) |

---

## 2. Transactional Notifications (`notifications/events.py`, `providers.py`, `delivery.py`)

### Event Catalogue (`AlertKind` — 12 Authoritative Sources)
| Audience | Alert Kind | Authoritative Source | Guard / Notes |
| --- | --- | --- | --- |
| Customer | `ORDER_CONFIRMED` | `OrderStatusHistory` (`CONFIRMED`) | Marketplace + `PAID`/`PARTIALLY_REFUNDED`/`REFUNDED` + `captured_at` |
| Customer | `SHIPPED` | `ShipmentEvent` (`PICKED_UP`) | Requires non-empty `awb_number`; includes `tracking_path` (`TRACKING_URL` required on WhatsApp) |
| Customer | `OUT_FOR_DELIVERY` | `ShipmentEvent` (`OUT_FOR_DELIVERY`) | Marketplace shipment event |
| Customer | `DELIVERED` | `ShipmentEvent` (`DELIVERED`) | Requires `carrier_verified=True` and `event_source="CARRIER_API"` |
| Customer | `RETURN_APPROVED` | `ReturnStatusHistory` (`APPROVED`) | Marketplace return |
| Customer | `REFUND_PROCESSED` | `RefundReconciliation` (`PROVIDER_READ`, `PROCESSED`) | Re-verified before dispatch; matches payment/amount/currency |
| Vendor | `KYC_STATUS` | `VendorStatusHistory` | `SUBMITTED`, `REVIEW_STARTED`, `APPROVED`, `CHANGES_REQUESTED`, `REJECTED`, `WITHDRAWN` |
| Vendor | `LISTING_DECISION` | `VendorOfferReview` | `APPROVED` or `REJECTED` with reviewer recorded |
| Vendor | `NEW_ORDER` | `VendorSubOrderStatusHistory` (`CONFIRMED`) | Order `PAID`, `captured_at` present, not `reconciliation_required` |
| Vendor | `LOW_STOCK` | `StockMovement` | Crossed below `low_stock_threshold > 0` for active tracked offer inventory |
| Vendor | `RETURN_REQUEST` | `ReturnStatusHistory` (`REQUESTED`) | Marketplace return |
| Vendor | `PAYOUT_RELEASED` | *(blocked — no confirmed payout release source yet)* | Intentionally omitted from `SUBJECTS` so it cannot send even if enabled |

### Provider Adapters & OTP Reuse
- **OTP:** `prepare_otp_request(channel, recipient, code)` / `send_phone_otp(...)` adapts existing ephemeral 6-digit challenges (no separate OTP store; codes/keys redacted from `repr()`).
- **Email:** **Resend** (`https://api.resend.com/emails`, `Idempotency-Key`). *(Amazon SES is listed as an optional alternative in the PDF and is not wired.)*
- **SMS / OTP:** **MSG91** (`https://control.msg91.com/api/v5/flow`).
- **WhatsApp:** **Meta WhatsApp Cloud API** (`https://graph.facebook.com/{version}/{phone_id}/messages`); requires explicit `whatsapp_consent_user_ids` and approved templates.
- **Vendor Preferences:** Reuses `vendors.notification_preference_services.evaluate_notification_preference()` (`KYC_UPDATE` email is mandatory; SMS/WhatsApp remain blocked until SPA-7 supports them).
- **Management Commands:**
  - `python manage.py collect_business_alerts --start <ISO8601> --end <ISO8601>` (max 7-day completed window, deduplicated via `alert_business_effect_once`).
  - `python manage.py dispatch_business_alerts --limit <1..100>` (permanent per-channel `AlertDispatch` claim: `CLAIMED` → `ACCEPTED` / `UNKNOWN`; never retries ambiguous submissions).

---

## 3. Remaining Blockers
- External provider credentials, sender domain verification, DLT/MSG91 templates, WhatsApp Business templates & consent records, and approved `tracking_origin`.
- Malware scanner & private storage backend configuration for ticket attachment uploads.
- Confirmed payout-release source event (`PAYOUT_RELEASED` remains blocked).
- Real Amazon SES adapter if chosen instead of Resend.
