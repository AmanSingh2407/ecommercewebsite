"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Download, Eye, X } from "lucide-react";
import { apiRequest } from "../../../lib/api";
import StoreShell, {
  StoreEmpty,
  StoreError,
  StoreLoading,
  StoreStatusBadge,
  formatDate,
  formatMoney,
  formatStoreError,
  getStoreList,
  storeBtnSecondary,
  useStoreToast,
} from "../../../components/shared/StoreShell";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1").replace(/\/+$/, "");

export default function InvoiceViewerPage() {
  const router = useRouter();
  const { toast, showToast, clearToast } = useStoreToast();

  const [invoices, setInvoices] = useState([]);
  const [selected, setSelected] = useState(null);
  const [lines, setLines] = useState([]);
  const [linesLoading, setLinesLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadInvoices = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("orders/marketplace/invoices/?page=1&page_size=50", {
        method: "GET",
        authenticated: true,
      });
      setInvoices(getStoreList(res));
    } catch (err) {
      if (err?.status === 401) {
        router.replace("/login?redirect=/invoice");
        return;
      }
      setError(formatStoreError(err, "Unable to load your invoices."));
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadInvoices();
  }, [loadInvoices]);

  const viewInvoice = async (inv) => {
    setSelected(inv);
    setLines([]);
    setLinesLoading(true);
    try {
      const res = await apiRequest(
        `orders/marketplace/invoices/${encodeURIComponent(inv.id)}/items/`,
        { method: "GET", authenticated: true }
      );
      setLines(getStoreList(res));
    } catch (err) {
      showToast(formatStoreError(err, "Unable to load invoice items."), "error");
    } finally {
      setLinesLoading(false);
    }
  };

  const downloadPdf = async (inv) => {
    try {
      const token =
        typeof window !== "undefined" ? localStorage.getItem("styla_access_token") : null;
      const res = await fetch(
        `${API_BASE}/orders/marketplace/invoices/${encodeURIComponent(inv.id)}/download/`,
        { headers: token ? { Authorization: `Bearer ${token}` } : {} }
      );
      if (!res.ok) throw new Error(`Download failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${inv.invoice_number || inv.id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      showToast("Invoice PDF downloaded.");
    } catch (err) {
      showToast(formatStoreError(err, "Unable to download PDF."), "error");
    }
  };

  return (
    <StoreShell
      title="My Invoices"
      subtitle="View order invoice details and download PDF copies."
      onRefresh={loadInvoices}
      refreshing={loading}
      toast={toast}
      onCloseToast={clearToast}
    >
      <StoreError message={error} onRetry={loadInvoices} />

      {loading ? (
        <StoreLoading label="Loading invoices..." />
      ) : invoices.length === 0 ? (
        <StoreEmpty
          title="No invoices available yet"
          description="Invoices for your marketplace orders will appear here once prepared."
        />
      ) : (
        <div className="space-y-4">
          {invoices.map((inv) => (
            <article
              key={inv.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-gray-100 bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div>
                <p className="text-sm font-bold">{inv.invoice_number}</p>
                <p className="mt-1 text-xs text-gray-500">
                  Order {inv.order_number} · {formatDate(inv.issue_date || inv.created_at)}
                </p>
                <p className="mt-1 text-sm font-semibold">
                  {formatMoney(inv.grand_total, inv.currency)}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <StoreStatusBadge value={inv.status} />
                <button type="button" onClick={() => viewInvoice(inv)} className={storeBtnSecondary}>
                  <Eye size={15} /> View
                </button>
                <button type="button" onClick={() => downloadPdf(inv)} className={storeBtnSecondary}>
                  <Download size={15} /> PDF
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl dark:bg-gray-900">
            <div className="mb-4 flex items-start justify-between border-b border-gray-100 pb-3 dark:border-gray-800">
              <div>
                <h2 className="text-lg font-bold">{selected.invoice_number}</h2>
                <p className="text-xs text-gray-500">
                  Supplier: {selected.supplier_legal_name || "—"}
                </p>
              </div>
              <button type="button" onClick={() => setSelected(null)} aria-label="Close">
                <X size={18} />
              </button>
            </div>
            {linesLoading ? (
              <p className="py-6 text-center text-sm text-gray-500">Loading items...</p>
            ) : (
              <div className="divide-y divide-gray-100 text-sm dark:divide-gray-800">
                {lines.map((line) => (
                  <div key={line.id} className="flex justify-between gap-3 py-3">
                    <div>
                      <p className="font-semibold">{line.product_name}</p>
                      <p className="text-xs text-gray-500">
                        Qty {line.quantity} · Tax {formatMoney(line.tax_amount, selected.currency)}
                      </p>
                    </div>
                    <p className="font-bold">{formatMoney(line.line_total, selected.currency)}</p>
                  </div>
                ))}
              </div>
            )}
            <div className="mt-4 flex justify-between border-t border-gray-100 pt-4 text-base font-extrabold dark:border-gray-800">
              <span>Grand Total</span>
              <span>{formatMoney(selected.grand_total, selected.currency)}</span>
            </div>
          </div>
        </div>
      )}
    </StoreShell>
  );
}
