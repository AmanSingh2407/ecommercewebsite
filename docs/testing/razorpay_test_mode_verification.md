# Marketplace Payment Phase 4G — Razorpay Test Mode Completion & Verification Report

## Final result — PASS (`ec3f9726`, 2026-12-30 IST)

The official Checkout SDK recovered and returned HTTP 200. A fresh Edge preflight opened Checkout and showed Netbanking before a replacement order was created. A final read of the expired diagnostic order returned `created`, zero paid and zero associated payments. The replacement ran against fresh disposable PostgreSQL 16.16. In Edge, Razorpay’s Canara Bank Test Mode mock returned success. The genuine Checkout handler submitted the signed callback, the application’s verification endpoint returned HTTP 200 and the browser displayed `VERIFIED!`.

| Evidence | Observed result |
|---|---|
| Local parent and payment | `3cb67ffc-569b-4671-b1a7-1661f7efd68b` and `f9ff8c2f-6935-4065-a090-57e068dbdc7b` |
| Provider order and payment | `order_UHxmTTad4XXOVk` and `pay_UHxnj3PklevbHW`, matching across Checkout, the app and authenticated provider reads |
| Capture | `54900` paise, `INR`, `CAPTURED`, zero refunded. Provider order `PAID`, `54900` paid, `0` due, one associated payment, receipt `mm_f9ff8c2f69354065a09057e068dbdc7b`. |
| Local settlement | Parent and vendor suborder `CONFIRMED`, parent payment status `PAID`, local payment `CAPTURED` for INR 549.00 with no reconciliation flag. |
| Stock | One hold changed to `CONSUMED`. On hand went from 10 to 9 and reserved stock from 1 to 0. Exactly one payment attempt and one settlement attempt after all replays. |
| Replay | The duplicate request returned HTTP 200 and the original attempt ID `45752fd0-d91c-41ca-be08-1cc9a5b91716`. Two concurrent settled replays returned `[200, 200]`. |
| Access and signature | Anonymous `401 unauthorized`, foreign customer `404 payment_unavailable`, missing signature `400 invalid_request`, mismatched order or payment ID with the original genuine signature `400 invalid_signature`. |
| Detail endpoints | Customer and admin payment detail both returned HTTP 200. Admin evidence identified `CALLBACK` as the verification source. |

The replacement launcher briefly failed with a missing closing brace in the newly added diagnostic guard. The disposable browser driver corrected just that inline script on the same order, and the harness generator was corrected for future runs. The browser still observed SDK console errors and a `400` on the Razorpay consent endpoint, but neither prevented this payment and callback. The original historical browser failure remains unconfirmed. Concurrent coverage here is duplicate verification after initial settlement.

Server exit was zero. Disposable Docker containers, PostgreSQL data and networks were removed. No application source, persistent configuration or Git history changed. No webhooks or Live Mode payments were used. The existing **113 passed, one skipped** regression results are preserved.

## Checkout diagnostics — `63bfd704`

The original launcher uses Razorpay’s Standard Checkout JavaScript handler. It passes the public Test Mode key ID, provider order ID, integer paise amount and `INR` into the SDK. The handler forwards the three genuine Checkout fields to the loopback `/callback/` endpoint. That endpoint calls the application’s verification API with the disposable customer JWT. This integration does not set `callback_url`, which is used for a separate redirect flow. The old `payment.failed` listener showed the provider description on the page but did not log it. The old launcher also had no SDK-load or callback-transport diagnostics.

Before creating a fresh order, an authenticated provider read confirmed that the prior order ID matched INR 549.00, 54,900 paise due and zero paid. In an isolated Edge profile, the original SDK request returned HTTP 200, the constructor was available and Checkout opened. The account displayed UPI, Cards, Netbanking, Wallet and Pay Later. Canara Bank led to Razorpay’s mock Netbanking screen with Success and Failure controls. No success control was submitted for the prior order. The probe observed a favicon 404, two SDK console errors and a consent endpoint HTTP 400, while Checkout still reached the mock bank. These observations do not establish a payment-method blocker. [Razorpay Standard Checkout and Test Mode methods](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps)

The disposable harness records allowlisted events for SDK load, initialization, open and dismiss, payment failure, callback receipt and callback HTTP/transport outcomes. Edge diagnostics report console category, HTTP status and network error without request bodies, signatures, credentials or URL query strings. The harness listener now follows the actual reservation deadline and allows a short callback processing window. Application source was unchanged.

One fresh isolated order was created after the browser preflight. Local order `c4ac602c-e7b7-456b-8be7-a51130992019`, local payment `304566fe-c5f6-46b8-bfdb-36ec45fcfadb`, Razorpay Test Mode order `order_UHwguNB39x0gRO`. The authenticated provider read matched the order ID, integer amount `54900`, `INR`, zero paid and full amount due. The Checkout key ID matched the initiation response. The reservation deadline was 23:16:09 IST.

**Confirmed blocker on the fresh attempt:** The localhost launcher returned HTTP 200, but Edge received `net::ERR_TIMED_OUT` for `https://checkout.razorpay.com/v1/checkout.js`. The parser stalled in the head, and when the request failed the page raised `ReferenceError` before wiring the button. A host HTTPS fetch timed out after 15 seconds with zero bytes and the disposable Docker fetch timed out during the TLS handshake. The Orders API had succeeded independently. The original-timeout browser did not produce comparable telemetry, so its exact cause and the underlying cause of the CDN timeouts remain unconfirmed. The 113-pass, one-skip regression evidence remains intact.

## Resume attempt — `6573026c`

**Status: blocked before payment completion.** The latest workspace source was mounted read-only. Fresh migrations and RBAC seeding succeeded against disposable PostgreSQL 16.16. The existing Antigravity launcher was reused with a localhost-only listener and streamed readiness output. The checkout page returned HTTP 200 and served the official Razorpay Checkout launcher. The manual handoff was sent when the page became available and repeated when the operator confirmed readiness. The launcher timed out without receiving a genuine callback. A final read-only Razorpay check returned HTTP 200 for both order detail and order payments. The order was still `created` with 0 paid, 54,900 paise due, and zero associated payments. This locates the observed block before backend signature verification. The browser-side reason remains unconfirmed.

| Evidence | Value |
|---|---|
| Local order | `75b27673-7564-4582-a03a-460fa75bf4f5` |
| Local payment | `04980601-2756-4632-98aa-01c90feb61cd` |
| Razorpay Test Mode order | `order_UHwKmpO0OJkjrl` |
| Server-calculated total | INR 549.00 (54,900 paise) |
| Stock before verification | 10 on hand, 1 reserved |
| Reservation deadline | 2026-12-29 22:55:11 IST |

Capture and signature verification, parent/suborder confirmation, exact-once stock consumption, and callback authorization, invalid-input, duplicate and concurrent checks remain pending. The temporary launcher omitted the old auxiliary mock that overrode signature verification. Browser automation was unavailable, and the Chrome DevTools port file was still absent. The reused listener waits 840 seconds and can stop before the 900-second reservation deadline. This is a launcher timing limitation. No new application defect was confirmed. Both disposable databases and all Phase 4G containers and networks were cleaned up. Application source and persistent configuration were unchanged. No webhook or invoice work was performed.

The Phase 4D–4F evidence is preserved. A separate network-isolated PostgreSQL 16.16 rerun finished with **113 passed, one audit-gated warehouse test skipped**, including the 45 checkout regressions and all eight initiation expiry tests. The initial rerun omitted synthetic gateway settings and the eight expiry cases stopped at ONLINE preview. With the same synthetic settings as Phase 4E, the full rerun exited zero in 160.949 seconds. Source inspection confirmed that the post-gateway expiry check still uses fresh time. The historical attempts are retained below.

**Date:** 2026-12-29  
**Workspace:** `D:\ecommerce-platform\backend`  
**Historical status before the final run:** **BLOCKED — Awaiting Manual Razorpay Test Mode Payment Completion**  
**Application Source Modified:** **None** (zero source edits, zero fabricated signatures, zero security bypasses, zero Git commits/pushes)

---

## 1. Execution Summary

Two isolated Phase 4G disposable environments (`PostgreSQL 16.16`, `--internal` DB network, localhost-only Checkout launcher at `http://127.0.0.1:18765/pay/`) were launched, migrated cleanly, and created real Razorpay **Test Mode** gateway orders:

| Attempt | Disposable Tag | Razorpay Test Mode Order ID | Local Order ID | Local Payment ID | Amount | Expires At | Outcome |
|---|---|---|---|---|---:|---|---|
| 1 | `716a9b31` | `order_UHvdDX0tN5kJla` | `e299aa13-a7f5-4f0b-ae5e-33f80c83d52a` | `e0e3b3d7-f7f2-43c9-bca3-7a190cc005a3` | `549.00 INR` (`54900` paise) | `2026-12-29T22:13:58.334356+05:30` | Timed out after 14 min (`SERVER_EXIT=2`); no callback received; cleaned up |
| 2 | `038c0a29` | `order_UHvyhxsDfZF1vq` | `5ca4e31b-6b58-47ac-870a-4b08cfdf8402` | `e28faaa8-cec1-4f81-a04c-78a2791fc02c` | `549.00 INR` (`54900` paise) | `2026-12-29T22:34:17.657926+05:30` | Browser subagent blocked (`DevToolsActivePort` ENOENT); manual checkout timed out after 14 min (`SERVER_EXIT=2`); cleaned up |

### Automated Browser Checkout Blocker (Attempt 2)
The authorized browser subagent could not attach to Google Chrome via `chrome_devtools` MCP:
- Error: `Could not find DevToolsActivePort for chrome at C:\Users\princ\AppData\Local\Google\Chrome\User Data\DevToolsActivePort (ENOENT: no such file or directory)`
- To enable automated checkout, Chrome must be running with remote debugging enabled at `chrome://inspect/#remote-debugging`.

- **Strict Compliance:** Per Phase 4G restrictions, **no payment signatures were fabricated, no verification bypasses were used, no Live Mode credentials were touched, and no application source files or persistent DBs were modified.**
- **Cleanup:** Both attempts ended with `LEFTOVER_CONTAINERS=NONE` and `LEFTOVER_NETWORKS=NONE`.

---

## 2. Task Completion Matrix

| Task | Description | Status |
|---|---|---|
| 1 | Review Phase 4D, 4E, and 4F reports | **Completed** |
| 2 | Recreate fresh fixtures in isolated Docker + PG 16.16 | **Completed** (ephemeral DB cleaned up after timeout) |
| 3 | Create fresh ONLINE order & Razorpay Test Mode order | **Completed** (`order_UHvdDX0tN5kJla`, `54900` paise / `INR`) |
| 4 | Complete Razorpay Test Mode payment via official Checkout flow | **BLOCKED** — timed out waiting for manual Test Mode checkout completion |
| 5–11 | Genuine signature verification, HTTP `/verify/`, status transitions, stock consumption, duplicate/concurrent verification, negative checks & financial snapshot post-capture | **PENDING** — requires genuine callback from Task 4 (script ready in `scratch/phase4g_server.py`) |
| 12 | Inspect whether payment capture / order lifecycle triggers invoice generation | **Completed** (see Section 3) |
| 13 | Audit `Invoice`, `InvoiceItem`, `InvoiceNumberSequence`, services, and PDF download APIs | **Completed** (see Section 3) |
| 14 | Preserve all `113` previously passing regression results | **Completed** (zero source files modified since Phase 4E) |

---

## 3. Invoice Architecture & Trigger Audit (Tasks 12 & 13 — Completed)

### Does payment completion or order lifecycle trigger invoice generation?
- **NO.** A repository-wide search across `backend/payments/*.py`, `backend/orders/*.py`, and `backend/shipping/*.py` confirms **zero** automatic calls to `prepare_invoice()`, `issue_invoice()`, `Invoice.objects.create()`, or `InvoiceNumberSequence` during payment verification, webhook processing, order confirmation, or shipment transitions.
- The only external reference to `Invoice` outside `orders/invoice_*.py` is read-only lookup in `backend/orders/return_services.py:223`.

### Existing Models (`backend/orders/models.py`)
- **`InvoiceNumberSequence`** (lines 636–660): Per-`(vendor, supplier_registration_ref, financial_year)` concurrency-safe numbering table (`UniqueConstraint` `inv_seq_uniq_scope`, `CheckConstraint` `inv_seq_identity_present`).
- **`Invoice`** (lines 663+): Seller/suborder-scoped immutable financial snapshot (`DRAFT`, `ISSUED`, `CANCELLED`), separating draft preparation (`is_legal_tax_invoice=False`, `issue_date=None`) from legal tax invoice issuance.
- **`InvoiceItem`**: Line-level GST breakdown (`cgst_amount`, `sgst_amount`, `igst_amount`, `utgst_amount`, `cess_amount`, `tax_amount`, `product_discount`, `coupon_discount`, `line_total`).

### Existing Services (`backend/orders/invoice_services.py`)
- **`prepare_invoice(*, suborder_id, actor, admin_mode=False)`** (lines 317–463): Implemented for **admin-only** `DRAFT` preparation (`PERM_INVOICE_MANAGE = "orders.invoice.manage"`, no superuser bypass, no vendor-affiliated admins). Uses PostgreSQL advisory lock (`pg_advisory_xact_lock`), creates `DRAFT-<uuid>` number, requires explicit `settings.INVOICE_DRAFT_CONTEXTS[suborder_id]` verified supplier/supply context, and blocks coupons (`coupon_tax_policy_unresolved`).
- **`issue_invoice()`** (lines 467–472): **Intentionally disabled** — raises `TaxInvoiceError(code="invoice_issuance_disabled")` pending approved statutory GST/e-invoice policy.
- **`next_invoice_number()`** (lines 297–299): **Intentionally disabled** — raises `TaxInvoiceError(code="invoice_issuance_disabled")`.
- **Scoped read services** (`scoped_invoices`, `get_invoice`, `list_customer_invoices`, `list_vendor_invoices`, `list_admin_invoices`, `invoice_page`): Customer scope **hides drafts** and only exposes `status=ISSUED, is_legal_tax_invoice=True, issue_date__isnull=False`.

### Existing REST APIs & PDF Rendering (`invoice_urls.py`, `invoice_views.py`, `invoice_permissions.py`, `invoice_pdf.py`)
- **Routes registered:**
  - Customer: `GET /api/v1/orders/marketplace/invoices/`, `<invoice_id>/`, `<invoice_id>/items/`, `<invoice_id>/download/`
  - Vendor OWNER: `GET /api/v1/vendor/invoices/`, `<invoice_id>/`, `<invoice_id>/items/`, `<invoice_id>/download/`
  - Admin: `GET /api/v1/admin/invoices/`, `<invoice_id>/`, `<invoice_id>/items/`, `<invoice_id>/download/`, `POST /api/v1/admin/invoices/prepare/`
- **Feature Gates (`invoice_permissions.py`):** Non-admin routes require `MARKETPLACE_INVOICES_ENABLED=True`, `MARKETPLACE_GST_ENABLED=True`, and marketplace order gates enabled; otherwise return `404 marketplace_invoices_disabled`.
- **Draft PDF (`invoice_pdf.py`):** ReportLab A4 PDF generator (`render_draft`) strictly limited to `status == "DRAFT"`, `is_legal_tax_invoice == False`, `issue_date == None`, watermarked **`"DRAFT — NOT A TAX INVOICE"`**. Returns `409 draft_unavailable` for non-draft records.

### Missing Functionality (Reported Only — Not Implemented)
1. Automatic event-driven draft or issued invoice generation upon payment capture, shipment dispatch, or delivery confirmation.
2. Approved statutory GST/e-invoice/IRN/QR policy and enabled `issue_invoice()` / `next_invoice_number()` implementation.
3. Customer-downloadable legal tax invoice PDF renderer (only draft watermarked PDF exists).
4. Approved supplier GST registration / state / place-of-supply data source replacing static `settings.INVOICE_DRAFT_CONTEXTS`.
5. Pre-tax vs post-tax coupon allocation policy for invoice preparation.
6. Automated invoice cancellation / credit note generation on returns/refunds.

---

## 4. Cleanup & Next Step

- **Cleanup Verified:** `LEFTOVER_CONTAINERS=NONE`, `LEFTOVER_NETWORKS=NONE`. Permanent containers (`ecom_backend`, `ecom_db`, `ecom_nginx`, `mv1d2b1-4c06725f-db`) untouched and healthy.
- **Note on Ephemeral Orders:** `order_UHvdDX0tN5kJla` and `order_UHvyhxsDfZF1vq` exist uncaptured in Razorpay's Test Mode sandbox (`amount_paid=0`). Both disposable PostgreSQL databases (`phase4g_live`) have been destroyed.
- **To Unblock Tasks 4–11 (choose one):**
  1. Enable Chrome remote debugging at `chrome://inspect/#remote-debugging` (confirming `DevToolsActivePort` exists) and reply **"ready"** so I can relaunch a fresh 15-minute checkout session and let the browser subagent complete `UPI → success@razorpay`.
  2. Reply **"ready for manual checkout"** when you are at your browser, and I will immediately launch a fresh 15-minute `http://127.0.0.1:18765/pay/` session for you to click **Pay INR 549.00 (Test Mode)**.
