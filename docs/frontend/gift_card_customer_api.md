# Gift Card Customer REST APIs (FE-1F Phase 2)

> **Base Path:** `/api/v1/gift-cards/`  
> **Postman Collection:** [`gift_cards_customer.postman_collection.json`](gift_cards_customer.postman_collection.json)  
> **Authentication:** `Authorization: Bearer <access_token>` (`IsActiveCustomer`) on all endpoints.  
> **Cache Header:** `Cache-Control: private, no-store` on all responses.  
> **Feature Gates (all default `False`):**
> - `GIFT_CARDS_ENABLED=False` → `404 gift_cards_disabled` on all 8 endpoints.
> - `GIFT_CARD_LIVE_PURCHASE_ENABLED=False` → `409 gift_card_purchase_disabled` on `POST /purchase/`.
> - `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False` → `409 gift_card_redemption_disabled` on `POST /redeem/`.

---

## 1. Endpoints Overview

| Method | Endpoint | Operation ID | Throttle | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/gift-cards/` | `gift_cards_list` | `60/min` | List customer's claimed gift cards (masked) |
| `GET` | `/api/v1/gift-cards/{card_id}/` | `gift_cards_retrieve` | `60/min` | Single gift card detail (owner only) |
| `POST` | `/api/v1/gift-cards/purchase/` | `gift_cards_purchase_create` | `15/min` | Initiate `PENDING_PAYMENT` purchase (`Idempotency-Key` required) |
| `GET` | `/api/v1/gift-cards/purchases/` | `gift_cards_purchases_list` | `60/min` | List customer's purchase history |
| `GET` | `/api/v1/gift-cards/purchases/{purchase_id}/` | `gift_cards_purchases_retrieve` | `60/min` | Purchase status (owner only) |
| `POST` | `/api/v1/gift-cards/balance/` | `gift_cards_balance_check` | `5/min` | Blind-index balance check (masked `404` on mismatch) |
| `GET` | `/api/v1/gift-cards/{card_id}/transactions/` | `gift_cards_transactions_list` | `60/min` | Paginated immutable transaction ledger (owner only) |
| `POST` | `/api/v1/gift-cards/redeem/` | `gift_cards_redeem` | `15/min` | Policy-gated redemption (no standalone fund deduction) |

> **Important:** All monetary amounts are exact integer **minor units** (e.g., `50000` = ₹500.00 INR). Plaintext gift card codes, blind-index digests, key versions, PIN hashes, and internal suspension notes are never returned.

---

## 2. Example Requests & Responses

### 2.1 `GET /api/v1/gift-cards/?page=1&page_size=20`
Optional filters: `status`, `currency` (3-letter ISO 4217).
```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "serial_number": "GC-8F4A912B3C4D",
      "masked_code": "XXXX-XXXX-XXXX-7K2M",
      "currency": "INR",
      "initial_amount_minor": 50000,
      "available_balance_minor": 35000,
      "reserved_balance_minor": 15000,
      "status": "ACTIVE",
      "claimed_at": "2026-12-30T10:00:00Z",
      "activated_at": "2026-12-30T10:00:00Z",
      "expires_at": null,
      "created_at": "2026-12-30T10:00:00Z"
    }
  ]
}
```

### 2.2 `POST /api/v1/gift-cards/purchase/`
Requires header `Idempotency-Key: <1-128 chars>`.
```json
{
  "currency": "INR",
  "amount_minor": 50000,
  "delivery_mode": "SELF"
}
```
Response `201 Created` (or `200 OK` on idempotent replay; `409 gift_card_purchase_disabled` while live gate is `False`):
```json
{
  "id": "00000000-0000-4000-8000-000000000002",
  "purchase_number": "GCP-1A2B3C4D5E6F",
  "currency": "INR",
  "amount_minor": 50000,
  "delivery_mode": "SELF",
  "recipient_email": "",
  "status": "PENDING_PAYMENT",
  "payment_required": true,
  "live_purchase_enabled": false,
  "expires_at": "2026-12-30T10:15:00Z",
  "activated_at": null,
  "created_at": "2026-12-30T10:00:00Z"
}
```

### 2.3 `POST /api/v1/gift-cards/balance/`
```json
{
  "code": "XXXX-XXXX-XXXX-XXXX-XXXX",
  "pin": "123456"
}
```
Response `200 OK`:
```json
{
  "serial_number": "GC-8F4A912B3C4D",
  "masked_code": "XXXX-XXXX-XXXX-7K2M",
  "currency": "INR",
  "available_balance_minor": 35000,
  "reserved_balance_minor": 15000,
  "status": "ACTIVE",
  "is_usable": true,
  "expires_at": null,
  "live_redemption_enabled": false
}
```
Missing codes, invalid formats, wrong PINs, and cards claimed by another customer all return identical `404 {"error_code": "gift_card_unavailable", "detail": "Gift card unavailable."}`.

### 2.4 `GET /api/v1/gift-cards/{card_id}/transactions/?page=1&page_size=20`
```json
{
  "count": 2,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000010",
      "sequence": 2,
      "tx_type": "RESERVE",
      "currency": "INR",
      "amount_minor": 15000,
      "available_delta_minor": -15000,
      "reserved_delta_minor": 15000,
      "available_after_minor": 35000,
      "reserved_after_minor": 15000,
      "reason": "Reserved balance for checkout.",
      "recorded_at": "2026-12-30T10:05:00Z"
    }
  ]
}
```

### 2.5 `POST /api/v1/gift-cards/redeem/`
Always returns **`409 gift_card_redemption_disabled`** while `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False`, and **`409 checkout_session_required`** if called without a checkout session. Standalone fund deduction is strictly prohibited.

---

## 3. Error Codes Summary

| HTTP | `error_code` | Meaning |
| --- | --- | --- |
| `400` | `invalid_request` / `invalid_currency` / `invalid_amount` | Missing `Idempotency-Key`, unknown field, or invalid format |
| `401` | *(DRF default)* | Missing or invalid Bearer JWT |
| `403` | *(DRF default)* | Account not an active customer |
| `404` | `gift_cards_disabled` | `GIFT_CARDS_ENABLED=False` |
| `404` | `card_not_found` / `purchase_not_found` | Missing or belongs to another customer |
| `404` | `gift_card_unavailable` | Masked lookup failure (missing, wrong PIN, or other owner) |
| `409` | `gift_card_purchase_disabled` | `GIFT_CARD_LIVE_PURCHASE_ENABLED=False` |
| `409` | `gift_card_redemption_disabled` | `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False` |
| `409` | `checkout_session_required` | Standalone redemption outside checkout rejected |
| `409` | `idempotency_conflict` | Key reused with different amount/currency/delivery |
| `429` | *(DRF throttle)* | Rate limit exceeded (`5/min` on balance lookup) |
| `503` | `gift_card_lookup_unavailable` | `GIFT_CARD_LOOKUP_KEYS` not configured |
