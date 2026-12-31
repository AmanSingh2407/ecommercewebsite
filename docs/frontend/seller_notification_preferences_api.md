# Seller Notification Preferences API (SPA-7)

## 1. Authentication & Authorization

- Prefix: `/api/v1/vendor/notification-preferences/`
- Requires `Authorization: Bearer <access_token>` for an active `OWNER` membership. `STAFF` accounts receive `403`.
- Ownership is **organization-scoped** (`vendors.Vendor`), derived strictly server-side from the authenticated membership. Never send `vendor_id`.
- Responses set `Cache-Control: private, no-store`.
- Throttles: `vendors_read` (`60/minute`) on `GET`, `vendors_write` (`20/minute`) on `PATCH`.

## 2. Fetch Notification Preferences

`GET /api/v1/vendor/notification-preferences/` — Read-only (creates **zero** database rows on `GET`).

```json
{
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "scope": "VENDOR",
  "vendor_status": "ACTIVE",
  "categories": [
    {
      "code": "NEW_ORDER",
      "label": "New Order",
      "group": "orders",
      "status": "supported",
      "available": true,
      "mandatory": false,
      "unavailable_reason": null
    },
    {
      "code": "SECURITY_ALERT",
      "label": "Security Alert",
      "group": "security",
      "status": "supported",
      "available": true,
      "mandatory": true,
      "unavailable_reason": null
    },
    {
      "code": "SETTLEMENT_UPDATE",
      "label": "Settlement Update",
      "group": "financial",
      "status": "planned",
      "available": false,
      "mandatory": false,
      "unavailable_reason": "financial_module_not_implemented"
    }
  ],
  "channels": [
    {
      "code": "EMAIL",
      "label": "Email",
      "preference_storage_available": true,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "email_credentials_unconfigured"
    },
    {
      "code": "SMS",
      "label": "SMS",
      "preference_storage_available": true,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "sms_gateway_unconfigured"
    },
    {
      "code": "IN_APP",
      "label": "In-App",
      "preference_storage_available": false,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "in_app_feed_not_implemented"
    },
    {
      "code": "PUSH",
      "label": "Push",
      "preference_storage_available": false,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "push_provider_not_configured"
    },
    {
      "code": "WHATSAPP",
      "label": "WhatsApp",
      "preference_storage_available": false,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "whatsapp_provider_not_configured"
    }
  ],
  "preferences": [
    {
      "category": "NEW_ORDER",
      "channel": "EMAIL",
      "enabled": true,
      "is_saved": false,
      "mandatory": false,
      "available": true,
      "editable": true,
      "unavailable_reason": null,
      "updated_at": null
    },
    {
      "category": "MARKETING_ANNOUNCEMENT",
      "channel": "EMAIL",
      "enabled": false,
      "is_saved": false,
      "mandatory": false,
      "available": true,
      "editable": true,
      "unavailable_reason": null,
      "updated_at": null
    },
    {
      "category": "SECURITY_ALERT",
      "channel": "EMAIL",
      "enabled": true,
      "is_saved": false,
      "mandatory": true,
      "available": true,
      "editable": false,
      "unavailable_reason": "mandatory_notification",
      "updated_at": null
    }
  ],
  "allowed_actions": ["update_preferences"],
  "delivery_dispatch_integrated": false,
  "limitations": [
    "Preferences are persisted for upcoming dispatch integration; no live dispatch consumer enforces them yet.",
    "Mandatory security, account, and KYC email alerts cannot be disabled.",
    "Marketing announcements default to opt-out (false).",
    "In-app, push, WhatsApp, and planned financial event categories are unavailable."
  ]
}
```

## 3. Update Notification Preferences (Atomic Bulk)

`PATCH /api/v1/vendor/notification-preferences/` — All-or-nothing atomic update (`1..50` entries). Returns `200 OK` with the full updated effective preference payload. Identical repeats create no duplicate rows and emit no redundant `NOTIFICATION_PREFERENCES_UPDATED` audit events.

```json
{
  "preferences": [
    { "category": "NEW_ORDER", "channel": "EMAIL", "enabled": true },
    { "category": "CUSTOMER_REVIEW", "channel": "EMAIL", "enabled": false },
    { "category": "MARKETING_ANNOUNCEMENT", "channel": "EMAIL", "enabled": false }
  ]
}
```

## 4. Supported Categories, Defaults & Mandatory Policies

| Category | Group | Status | Mandatory | Default EMAIL | Default SMS |
|---|---|---|---|---|---|
| `NEW_ORDER`, `ORDER_STATUS_UPDATE`, `ORDER_CANCELLED` | orders | supported | No | `true` | `false` |
| `SHIPMENT_UPDATE`, `DELIVERY_UPDATE` | fulfillment | supported | No | `true` | `false` |
| `RETURN_REQUEST` | returns | supported | No | `true` | `false` |
| `LOW_STOCK_ALERT`, `OUT_OF_STOCK_ALERT` | inventory | supported | No | `true` | `false` |
| `CUSTOMER_REVIEW` | reviews | supported | No | `true` | `false` |
| `MARKETING_ANNOUNCEMENT` | marketing | supported | No | `false` (opt-in) | `false` |
| `VENDOR_ACCOUNT_UPDATE`, `KYC_UPDATE`, `SECURITY_ALERT` | account / security | supported | **Yes (locked)** | `true` | `false` |
| `REFUND_UPDATE`, `SETTLEMENT_UPDATE`, `PAYOUT_UPDATE` | financial | **planned** | No | unavailable | unavailable |

## 5. Preference Storage vs. Delivery Enforcement

- **Storage available:** `EMAIL` and `SMS` (strictly for supported categories).
- **Storage unavailable (mutations return `400`):** `IN_APP`, `PUSH`, `WHATSAPP`, and `planned` financial categories.
- **Delivery enforcement:** `delivery_dispatch_integrated` is currently `false` — preferences are stored for upcoming dispatch integration. Existing authentication OTP and security emails remain untouched and cannot be suppressed.

## 6. Allowed Actions & Error Responses

- `allowed_actions`: `["update_preferences"]` for non-suspended, non-closed `OWNER`; `[]` for `SUSPENDED` or `CLOSED` vendor.
- `400`: unknown category/channel, duplicate entry, non-boolean `enabled`, mandatory locked alert, unavailable channel/category, empty list, `> 50` entries, or unexpected field (`vendor_id`).
- `401`: missing/expired JWT.
- `403`: `STAFF` role or `SUSPENDED` vendor mutation.
- `409`: `CLOSED` vendor or conflict.
- `429`: rate limit exceeded.

## 7. Frontend Field Mapping

| UI State | Field |
|---|---|
| Toggle checked | `enabled` |
| Toggle disabled / lock icon | `!editable` (show tooltip from `unavailable_reason`) |
| Mandatory badge | `mandatory` |
| Saved vs. default indicator | `is_saved` |
| Delivery readiness banner | `channel.delivery_available`, `delivery_dispatch_integrated` |
| Save button enabled | `allowed_actions.includes("update_preferences")` |

## 8. Ready-to-Use Axios Examples

```js
import axios from "axios";

const api = axios.create({
  baseURL: process.env.REACT_APP_API_URL || "http://127.0.0.1:8000",
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// 1. Fetch notification preferences
export const fetchNotificationPreferences = () =>
  api.get("/api/v1/vendor/notification-preferences/").then((r) => r.data);

// 2. Update a single preference
export const updateSinglePreference = (category, channel, enabled) =>
  api
    .patch("/api/v1/vendor/notification-preferences/", {
      preferences: [{ category, channel, enabled }],
    })
    .then((r) => r.data);

// 3. Update multiple preferences atomically
export const updateNotificationPreferences = (preferences) =>
  api
    .patch("/api/v1/vendor/notification-preferences/", { preferences })
    .then((r) => r.data);

// 4. Render disabled or locked setting helper
export const isPreferenceToggleDisabled = (pref, allowedActions) =>
  !allowedActions.includes("update_preferences") || !pref.available || pref.mandatory || !pref.editable;

// 5. Handle API errors
export const getNotificationPrefError = (error) => {
  const status = error?.response?.status;
  const data = error?.response?.data;
  if (status === 401) return "Please sign in again.";
  if (status === 403) return "You do not have permission to update preferences.";
  if (status === 409) return data?.detail || "Preferences cannot be updated in current vendor state.";
  if (status === 429) return "Too many requests. Please try again shortly.";
  if (status === 400) return data?.detail || "Invalid notification preference update.";
  return "Unable to load notification preferences.";
};
```
