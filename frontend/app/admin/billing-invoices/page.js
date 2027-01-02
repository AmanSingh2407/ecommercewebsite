"use client";

import { useCallback, useEffect, useState } from "react";
import { Download, Eye, X } from "lucide-react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnSecondary,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  formatAdminMoney,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1").replace(/\/+$/, "");

export default function AdminBillingInvoicesPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [invoices, setInvoices] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [orderSearch, setOrderSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);
  const [items, setItems] = useState([]);
  const [itemsLoading, setItemsLoading] = useState(false);

  const loadInvoices = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (statusFilter) qs.set("status", statusFilter);
      if (orderSearch.trim()) qs.set("order_number", orderSearch.trim());

      const res = await apiRequest(`admin/invoices/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setInvoices(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load invoices."));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, orderSearch]);

  useEffect(() => {
    loadInvoices();
  }, [loadInvoices]);

  const viewInvoice = async (invoice) => {
    setSelected(invoice);
    setItems([]);
    setItemsLoading(true);
    try {
      const res = await apiRequest(`admin/invoices/${encodeURIComponent(invoice.id)}/items/`, {
        method: "GET",
        authenticated: true,
      });
      setItems(extractAdminList(res));
    } catch (err) {
      showToast(formatAdminError(err, "Unable to load invoice lines."), "error");
    } finally {
      setItemsLoading(false);
    }
  };

  const downloadInvoice = async (invoice) => {
    try {
      const token =
        typeof window !== "undefined" ? localStorage.getItem("styla_access_token") : null;
      const res = await fetch(
        `${API_BASE}/admin/invoices/${encodeURIComponent(invoice.id)}/download/`,
        {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        }
      );
      if (!res.ok) {
        throw new Error(`Download failed (${res.status})`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${invoice.invoice_number || invoice.id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      showToast("Invoice downloaded.");
    } catch (err) {
      showToast(formatAdminError(err, "Unable to download invoice."), "error");
    }
  };

  const columns = [
    {
      key: "invoice_number",
      label: "Invoice #",
      render: (inv) => <span className="font-semibold text-gray-900">{inv.invoice_number}</span>,
    },
    { key: "order_number", label: "Order #" },
    { key: "suborder_number", label: "Suborder #" },
    {
      key: "grand_total",
      label: "Total",
      render: (inv) => <span className="font-semibold">{formatAdminMoney(inv.grand_total, inv.currency)}</span>,
    },
    { key: "status", label: "Status", render: (inv) => <AdminStatusBadge value={inv.status} /> },
    { key: "issue_date", label: "Issued", render: (inv) => formatAdminDate(inv.issue_date || inv.created_at) },
    {
      key: "actions",
      label: "Actions",
      align: "right",
      render: (inv) => (
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => viewInvoice(inv)}
            className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
          >
            <Eye size={14} /> View
          </button>
          <button
            type="button"
            onClick={() => downloadInvoice(inv)}
            className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
          >
            <Download size={14} /> PDF
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Invoices"
        subtitle="Inspect draft and issued marketplace invoices and download PDFs."
        onRefresh={loadInvoices}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadInvoices} />

      <AdminDataTable
        columns={columns}
        rows={invoices}
        loading={loading}
        emptyTitle="No invoices found"
        search={orderSearch}
        onSearchChange={(val) => {
          setPage(1);
          setOrderSearch(val);
        }}
        searchPlaceholder="Filter by order number..."
        filters={
          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            className={`${adminInput} w-auto py-2 text-xs`}
          >
            <option value="">All Statuses</option>
            <option value="DRAFT">Draft</option>
            <option value="ISSUED">Issued</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-start justify-between border-b border-gray-100 pb-4">
              <div>
                <h2 className="text-lg font-bold text-gray-900">{selected.invoice_number}</h2>
                <p className="text-xs text-gray-500">
                  Order {selected.order_number} · Supplier: {selected.supplier_legal_name || "—"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close modal"
                className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100"
              >
                <X size={18} />
              </button>
            </div>

            {itemsLoading ? (
              <p className="py-8 text-center text-sm text-gray-500">Loading line items...</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-3 py-2">Product</th>
                      <th className="px-3 py-2">HSN</th>
                      <th className="px-3 py-2">Qty</th>
                      <th className="px-3 py-2">Tax</th>
                      <th className="px-3 py-2 text-right">Line Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {items.map((line) => (
                      <tr key={line.id}>
                        <td className="px-3 py-2 font-medium">{line.product_name}</td>
                        <td className="px-3 py-2 text-gray-500">{line.hsn_sac_code || "—"}</td>
                        <td className="px-3 py-2">{line.quantity}</td>
                        <td className="px-3 py-2">{formatAdminMoney(line.tax_amount, selected.currency)}</td>
                        <td className="px-3 py-2 text-right font-semibold">
                          {formatAdminMoney(line.line_total, selected.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="mt-5 flex justify-end gap-2 border-t border-gray-100 pt-4">
              <button type="button" onClick={() => downloadInvoice(selected)} className={adminBtnSecondary}>
                <Download size={14} /> Download PDF
              </button>
            </div>
          </div>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
