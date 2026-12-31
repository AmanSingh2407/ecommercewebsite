# Seller Invoices API (Non-Statutory Drafts)

> **Scope:** 4 **read-only** operations under `/api/v1/vendor/invoices/`.  
> **App:** `orders` | **Feature Gates (all required, default `False` → `404`):** `MARKETPLACE_INVOICES_ENABLED`, `MARKETPLACE_GST_ENABLED`, plus the 4-flag marketplace orders chain (`PUBLIC_CATALOG`, `CART`, `CHECKOUT`, `ORDERS`).  
> **Legal Warning:** These endpoints serve **non-statutory draft invoices only** (`is_legal_tax_invoice: false`). Legally compliant GST tax invoice issuance remains **disabled / `POLICY_BLOCKED`** pending formal tax & legal sign-off (SPA-4A T01–T05).

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>`.
- Active vendor **`OWNER`** only (`STAFF` denied `403`). Scoped strictly to the vendor's own invoices.

## 2. Endpoints (4 Unique Read-Only Operations)

| Method | Path | Operation ID | Query / Response |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/invoices/` | `vendor_invoice_list` | Filters: `status` (`DRAFT`, `ISSUED`, `CANCELLED`), `financial_year`, `invoice_number`, `order_number`, `suborder_number`, `date_from`, `date_to`, `page`, `page_size`. |
| `GET` | `/api/v1/vendor/invoices/{invoice_id}/` | `vendor_invoice_detail` | Full draft snapshot including masked supplier GSTIN (`supplier_gstin_masked`), place of supply, CGST/SGST/IGST/UTGST/cess breakdowns, discounts, shipping/COD fees, and `grand_total` (decimal strings). |
| `GET` | `/api/v1/vendor/invoices/{invoice_id}/items/` | `vendor_invoice_items` | Paginated invoice line items. |
| `GET` | `/api/v1/vendor/invoices/{invoice_id}/download/` | `vendor_invoice_download` | Returns an `application/pdf` draft attachment, clearly marked non-statutory. |

## 3. Frontend Field Mapping & Limitations

- Always check `is_legal_tax_invoice` before displaying "Tax Invoice" labels — while `false`, display **"Draft — Not a Statutory Tax Invoice"**.
- Render all tax and total fields (`gross_merchandise_total`, `taxable_value`, `cgst_total`, `sgst_total`, `igst_total`, `utgst_total`, `cess_total`, `grand_total`) directly as returned decimal strings with `currency`.
- Sellers cannot generate, issue, cancel, or edit invoices (draft preparation is admin-only via `/api/v1/admin/invoices/prepare/`).
- Errors: `400` invalid input, `401` JWT required, `403` access denied, `404` disabled/unavailable, `409` missing trusted context/unavailable draft, `429` throttled, `503` unavailable.

## 4. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const invApi = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/invoices`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const listVendorInvoices = (params?: {
  status?: "DRAFT" | "ISSUED" | "CANCELLED";
  financial_year?: string;
  order_number?: string;
  page?: number;
}) => invApi.get("/", { params }).then((r) => r.data);

export const getVendorInvoice = (invoiceId: string) =>
  invApi.get(`/${invoiceId}/`).then((r) => r.data);

export const downloadDraftInvoicePdf = (invoiceId: string) =>
  invApi.get(`/${invoiceId}/download/`, { responseType: "blob" }).then((r) => r.data);
```
