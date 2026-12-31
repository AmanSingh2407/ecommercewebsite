# MindManthan — New Frontend API Endpoints (FE-1B through FE-1F)

**Date:** 2026-12-30  
**OpenAPI Schema:** `schema.yml` (**`488` paths / `619` unique operations**, `0` warnings, `0` duplicates)  
**Total Newly Implemented Operations:** **`29`** (`5` Admin Customers + `2` Public Offers + `5` Contact Us & Admin Inquiries + `8` Gift Card Customer + `9` Gift Card Admin)

---

## Base URLs (Important Distinction)

| Environment | Base URL | Status |
| --- | --- | --- |
| **Local Development (Docker / Nginx)** | **`http://localhost:8000`** | Synchronized & verified locally (FE-1G) |
| **Swagger UI / ReDoc / OpenAPI** | `http://localhost:8000/api/docs/` · `/api/redoc/` · `/api/schema/` | Live locally |
| **Remote Production** | *(Not deployed — requires explicit deployment authorization)* | Do **NOT** assume FE-1B–FE-1F routes exist in production yet |

> Always preserve trailing slashes (`/`). Send `Authorization: Bearer <access_token>` on authenticated routes.  
> Handle error envelope `{"error_code": "...", "detail": "..."}` (plus standard DRF validation errors).

---

## Feature Flag & Policy Status (All Default `False`)

| Module | Flag(s) | Current Local State |
| --- | --- | --- |
| Admin Customers (FE-1B) | None | **Live locally** |
| Contact Us & Admin Inquiries (FE-1D) | None (`COM_NOTIFICATION_DELIVERY_ENABLED=False`) | **Live locally** (email delivery disabled) |
| Public Offers & Coupons (FE-1C) | All 8 `MARKETPLACE_*` flags | **`False`** → returns `404 marketplace_promotions_disabled`; checkout coupon application blocked pending `INV-P05a` |
| Gift Cards Customer & Admin (FE-1F) | `GIFT_CARDS_ENABLED`, `GIFT_CARD_LIVE_PURCHASE_ENABLED`, `GIFT_CARD_LIVE_REDEMPTION_ENABLED` | **All `False`** → returns `404 gift_cards_disabled`; live purchase/redemption blocked pending `GC-P01`–`GC-P11` |

---

## 1. Admin Customer Management — FE-1B (`5` ops)

**Auth/RBAC:** Bearer JWT for an unaffiliated, non-superuser active admin (`is_superuser=True` and active vendor members are denied `403`).  
**Postman:** `admin_customers.postman_collection.json` · **Full Guide:** `admin_customers_api.md`

| Method | Path | Operation ID | RBAC Permission |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/customers/` | `admin_customers_list` | `customers.customer.view` |
| `GET` | `/api/v1/admin/customers/stats/` | `admin_customers_stats` | `customers.customer.view` |
| `GET` | `/api/v1/admin/customers/{customer_id}/` | `admin_customers_retrieve` | `customers.customer.view` |
| `POST` | `/api/v1/admin/customers/{customer_id}/block/` | `admin_customers_block` | `customers.customer.manage` |
| `POST` | `/api/v1/admin/customers/{customer_id}/unblock/` | `admin_customers_unblock` | `customers.customer.manage` |

- **Query filters (`list`):** `page`, `page_size` (1–50), `search`, `status`, `registered_from`, `registered_to`, `ordering`.
- **Block body:** `{"reason": "Repeated fraudulent chargeback disputes."}` (5–500 chars; revokes tokens, invalidates active access JWT, preserves orders/payments, audits to `LogEntry`).
- **Unblock body:** `{"reason": "Identity verified."}` (optional; **`blocked` → `active` only** — rejects `suspended` with `409 suspended_cannot_unblock`).
- **Errors:** `400`, `401`, `403`, `404 customer_not_found`, `409 already_blocked|suspended_cannot_unblock|invalid_status_transition|account_inactive`, `429`.

---

## 2. Public Offers & Coupons — FE-1C (`2` new ops + existing `preview/`)

**Auth:** Public (`AllowAny`) on `offers/` and `offers/{code}/`; Customer JWT on `preview/`.  
**Feature Gate:** All 8 `MARKETPLACE_*` flags (`404 marketplace_promotions_disabled` while `False`).  
**Postman:** `public_offers_coupons.postman_collection.json` · **Full Guide:** `public_offers_api.md`

| Method | Path | Operation ID | Auth |
| --- | --- | --- | --- |
| `GET` | `/api/v1/promotions/marketplace/offers/` | `marketplace_public_offers_list` | Public |
| `GET` | `/api/v1/promotions/marketplace/offers/{code}/` | `marketplace_public_offer_detail` | Public |
| `POST` | `/api/v1/promotions/marketplace/preview/` *(existing)* | `marketplace_customer_coupon_preview` | Customer JWT |

- **Query filters (`offers/`):** `search`, `scope` (`PLATFORM`|`VENDOR`), `vendor_id`, `vendor_slug`, `category_id`, `product_id`, `discount_type` (`PERCENTAGE`|`FIXED_AMOUNT`), `currency`, `ordering`, `page`, `page_size`.
- **Discovery response flags:** Always returns `discovery_only: true`, `tax_policy_resolved: false`, `checkout_application_enabled: false`.
- **Hidden/expired/private/exhausted codes:** Masked `404 offer_not_found`.
- **Errors:** `400`, `404 marketplace_promotions_disabled|offer_not_found`, `429`.

---

## 3. Contact Us & Admin Inquiries — FE-1D (`5` ops)

**Postman:** `contact_us.postman_collection.json` · **Full Guide:** `contact_us_api.md`

| Method | Path | Operation ID | Auth / RBAC |
| --- | --- | --- | --- |
| `POST` | `/api/v1/contact/` | `public_contact_submit` | Public or Bearer JWT (`5/min` throttle) |
| `GET` | `/api/v1/admin/contact-messages/` | `admin_contact_messages_list` | `content.contact.view` |
| `GET` | `/api/v1/admin/contact-messages/stats/` | `admin_contact_messages_stats` | `content.contact.view` |
| `GET` | `/api/v1/admin/contact-messages/{message_id}/` | `admin_contact_messages_retrieve` | `content.contact.view` |
| `PATCH` | `/api/v1/admin/contact-messages/{message_id}/status/` | `admin_contact_messages_update_status` | `content.contact.manage` |

- **Public submit body:** `{"full_name", "email", "phone" (opt), "subject", "message"}` (`website` honeypot must remain empty). Returns `201` with `reference_code` (`CNT-...`), `status: "NEW"`, `notification_queued: false`.
- **Admin status update body:** `{"status": "IN_PROGRESS|RESOLVED|CLOSED", "note": "..."}` (`CLOSED` is terminal).
- **Errors:** `400 invalid_input|unsafe_content|spam_detected`, `401`, `403`, `404 not_found`, `405` on `GET /contact/`, `409 duplicate_submission|invalid_status_transition`, `429`.

---

## 4. Gift Card Customer APIs — FE-1F Phase 2 (`8` ops)

**Auth:** Customer JWT (`IsActiveCustomer`).  
**Feature Gates:** `GIFT_CARDS_ENABLED=False` (`404 gift_cards_disabled`), `GIFT_CARD_LIVE_PURCHASE_ENABLED=False` (`409`), `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False` (`409`).  
**Postman:** `gift_cards_customer.postman_collection.json` · **Full Guide:** `gift_card_customer_api.md`

| Method | Path | Operation ID | Throttle |
| --- | --- | --- | --- |
| `GET` | `/api/v1/gift-cards/` | `gift_cards_list` | `60/min` |
| `GET` | `/api/v1/gift-cards/{card_id}/` | `gift_cards_retrieve` | `60/min` |
| `POST` | `/api/v1/gift-cards/purchase/` | `gift_cards_purchase_create` | `15/min` |
| `GET` | `/api/v1/gift-cards/purchases/` | `gift_cards_purchases_list` | `60/min` |
| `GET` | `/api/v1/gift-cards/purchases/{purchase_id}/` | `gift_cards_purchases_retrieve` | `60/min` |
| `POST` | `/api/v1/gift-cards/balance/` | `gift_cards_balance_check` | `5/min` |
| `GET` | `/api/v1/gift-cards/{card_id}/transactions/` | `gift_cards_transactions_list` | `60/min` |
| `POST` | `/api/v1/gift-cards/redeem/` | `gift_cards_redeem` | `15/min` |

- **Monetary units:** Exact integer **minor units** (e.g. `50000` = ₹500.00 INR). Codes are always masked (`XXXX-XXXX-XXXX-7K2M`).
- **Purchase:** Requires `Idempotency-Key` header; body `{"currency": "INR", "amount_minor": 50000, "delivery_mode": "SELF"}`.
- **Balance:** Body `{"code": "...", "pin": "..."}` — returns masked `404 gift_card_unavailable` on missing/wrong-PIN/other-owner.
- **Redeem:** Standalone redemption without a checkout session is strictly rejected (`409 checkout_session_required`).

---

## 5. Gift Card Admin APIs — FE-1F Phase 3 (`9` ops)

**Auth/RBAC:** Unaffiliated non-superuser RBAC admin (`403` for superuser bypass, vendors, and customers).  
**Feature Gate:** `GIFT_CARDS_ENABLED=False` (`404 gift_cards_disabled`).  
**Postman:** `gift_cards_admin.postman_collection.json` · **Full Guide:** `gift_card_admin_api.md`

| Method | Path | Operation ID | RBAC Permission |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/gift-cards/` | `admin_gift_cards_list` | `gift_cards.card.view` |
| `GET` | `/api/v1/admin/gift-cards/stats/` | `admin_gift_cards_stats` | `gift_cards.reconciliation.view` |
| `GET` | `/api/v1/admin/gift-cards/reconciliation/` | `admin_gift_cards_reconciliation` | `gift_cards.reconciliation.view` |
| `GET` | `/api/v1/admin/gift-cards/purchases/` | `admin_gift_cards_purchases_list` | `gift_cards.card.view` |
| `GET` | `/api/v1/admin/gift-cards/purchases/{purchase_id}/` | `admin_gift_cards_purchases_retrieve` | `gift_cards.card.view` |
| `GET` | `/api/v1/admin/gift-cards/{card_id}/` | `admin_gift_cards_retrieve` | `gift_cards.card.view` |
| `GET` | `/api/v1/admin/gift-cards/{card_id}/transactions/` | `admin_gift_cards_transactions_list` | `gift_cards.card.view` |
| `POST` | `/api/v1/admin/gift-cards/{card_id}/suspend/` | `admin_gift_cards_suspend` | `gift_cards.card.manage` |
| `POST` | `/api/v1/admin/gift-cards/{card_id}/reactivate/` | `admin_gift_cards_reactivate` | `gift_cards.card.manage` |

- **Suspend/Reactivate body:** `{"reason": "..."}` (mandatory, 5–500 chars; writes immutable `LogEntry` audit trail).
- **Reconciliation:** Read-only check verifying `SUM(available_delta_minor)` and `SUM(reserved_delta_minor)` equal stored card balances and transaction sequences are contiguous `1..N`.
- **Errors:** `400`, `401`, `403`, `404 gift_cards_disabled|card_not_found|purchase_not_found`, `409 invalid_status_transition|card_expired`, `429`.

---

## 6. Gift Card Checkout Integration — FE-1F Phase 4 (Internal Foundation Only)

See `gift_card_checkout_integration.md`. No live checkout routes are exposed yet pending `GC-P01`–`GC-P04` and `FIN-4`.
