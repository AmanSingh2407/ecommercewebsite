# Admin Gift Card Management APIs (FE-1F Phase 3)

> **Base Path:** `/api/v1/admin/gift-cards/`  
> **Postman Collection:** [`gift_cards_admin.postman_collection.json`](gift_cards_admin.postman_collection.json)  
> **Feature Gate:** Requires `GIFT_CARDS_ENABLED=True` (defaults `False` → `404 gift_cards_disabled`).  
> **Cache Header:** `Cache-Control: private, no-store` on all responses.  
> **Strict RBAC:** Unaffiliated non-superuser active admins only (`is_superuser=True` and active vendor-affiliated accounts are denied **`403`**). Permissions are **not** auto-granted to existing roles.

---

## 1. Endpoints Overview

| Method | Path | Operation ID | Permission | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/gift-cards/` | `admin_gift_cards_list` | `gift_cards.card.view` | Paginated, filtered, searchable card list |
| `GET` | `/api/v1/admin/gift-cards/stats/` | `admin_gift_cards_stats` | `gift_cards.reconciliation.view` | Status counts & currency-separated balance summaries |
| `GET` | `/api/v1/admin/gift-cards/reconciliation/` | `admin_gift_cards_reconciliation` | `gift_cards.reconciliation.view` | Read-only ledger-vs-balance reconciliation |
| `GET` | `/api/v1/admin/gift-cards/purchases/` | `admin_gift_cards_purchases_list` | `gift_cards.card.view` | Paginated purchase order list |
| `GET` | `/api/v1/admin/gift-cards/purchases/{purchase_id}/` | `admin_gift_cards_purchases_retrieve` | `gift_cards.card.view` | Purchase detail + linked masked card |
| `GET` | `/api/v1/admin/gift-cards/{card_id}/` | `admin_gift_cards_retrieve` | `gift_cards.card.view` | Masked card detail + admin audit history |
| `GET` | `/api/v1/admin/gift-cards/{card_id}/transactions/` | `admin_gift_cards_transactions_list` | `gift_cards.card.view` | Paginated immutable ledger entries |
| `POST` | `/api/v1/admin/gift-cards/{card_id}/suspend/` | `admin_gift_cards_suspend` | `gift_cards.card.manage` | Suspend card with required reason & audit log |
| `POST` | `/api/v1/admin/gift-cards/{card_id}/reactivate/` | `admin_gift_cards_reactivate` | `gift_cards.card.manage` | Reactivate suspended non-expired card with reason |

> **Restricted by Design:** Zero `DELETE`, zero manual activation, and zero arbitrary balance-adjustment endpoints exist. All monetary values are integer **minor units** grouped strictly by ISO 4217 currency. Never exposes plaintext codes, `code_blind_index`, `code_key_version`, or `pin_hash`.

---

## 2. Key Filters & Bodies

- **Card / Purchase Filters:** `page` (≥ 1), `page_size` (1–50), `search`, `status`, `currency`, `customer_id`, `created_from`, `created_to` (`YYYY-MM-DD`), `ordering`. Unknown or repeated query params return `400`.
- **Reconciliation Filters:** `currency`, `card_id`, `mismatches_only` (`true`/`false`), `page`, `page_size`.
- **Suspend / Reactivate Body:**
  ```json
  {
    "reason": "Suspicious purchase pattern investigation."
  }
  ```
  `reason` is mandatory (5–500 chars). Every transition writes a structured JSON `LogEntry` audit record (`module: "admin_gift_cards"`).

---

## 3. Sample Responses

### `GET /api/v1/admin/gift-cards/stats/`
```json
{
  "total_cards": 2,
  "pending_activation_cards": 0,
  "active_cards": 2,
  "depleted_cards": 0,
  "suspended_cards": 0,
  "expired_cards": 0,
  "cancelled_cards": 0,
  "refunded_cards": 0,
  "total_purchases": 1,
  "pending_payment_purchases": 1,
  "activated_purchases": 0,
  "balances_by_currency": [
    {
      "currency": "INR",
      "card_count": 1,
      "initial_total_minor": 100000,
      "available_total_minor": 75000,
      "reserved_total_minor": 25000
    }
  ]
}
```

### `GET /api/v1/admin/gift-cards/reconciliation/`
```json
{
  "all_balanced": true,
  "checked_count": 2,
  "balanced_count": 2,
  "mismatch_count": 0,
  "currency_totals": [
    {
      "currency": "INR",
      "card_count": 1,
      "card_available_minor": 75000,
      "card_reserved_minor": 25000,
      "ledger_available_minor": 75000,
      "ledger_reserved_minor": 25000,
      "balanced": true
    }
  ],
  "count": 2,
  "page": 1,
  "page_size": 20,
  "results": []
}
```
