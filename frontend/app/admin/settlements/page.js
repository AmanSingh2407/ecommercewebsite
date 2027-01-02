"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  formatAdminMoney,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminVendorLedgerPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [transactions, setTransactions] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [currency, setCurrency] = useState("INR");
  const [vendorId, setVendorId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);

  const loadLedger = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: "20",
        currency,
      });
      if (vendorId.trim()) qs.set("vendor_id", vendorId.trim());

      const res = await apiRequest(`admin/finance/transactions/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setTransactions(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load vendor ledger."));
    } finally {
      setLoading(false);
    }
  }, [page, currency, vendorId]);

  useEffect(() => {
    loadLedger();
  }, [loadLedger]);

  const openDetail = async (id) => {
    try {
      const detail = await apiRequest(
        `admin/finance/transactions/${encodeURIComponent(id)}/`,
        { method: "GET", authenticated: true }
      );
      setSelected(detail);
    } catch (err) {
      showToast(formatAdminError(err, "Unable to load journal entries."), "error");
    }
  };

  const columns = [
    { key: "id", label: "Transaction ID", render: (tx) => <span className="font-mono text-xs">{tx.id}</span> },
    { key: "vendor_id", label: "Vendor ID", render: (tx) => <span className="font-mono text-xs">{tx.vendor_id}</span> },
    { key: "source_domain", label: "Source" },
    { key: "effect", label: "Effect", render: (tx) => <AdminStatusBadge value={tx.effect} /> },
    { key: "currency", label: "Currency" },
    { key: "recorded_at", label: "Recorded", render: (tx) => formatAdminDate(tx.recorded_at) },
    {
      key: "actions",
      label: "Entries",
      align: "right",
      render: (tx) => (
        <button
          type="button"
          onClick={() => openDetail(tx.id)}
          className="text-xs font-semibold text-red-600 hover:underline"
        >
          View Entries
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Vendor Ledger"
        subtitle="Immutable sealed double-entry accounting transactions across all sellers."
        onRefresh={loadLedger}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadLedger} />

      <AdminDataTable
        columns={columns}
        rows={transactions}
        loading={loading}
        emptyTitle="No ledger transactions found"
        search={vendorId}
        onSearchChange={(val) => {
          setPage(1);
          setVendorId(val);
        }}
        searchPlaceholder="Filter by vendor UUID..."
        filters={
          <select
            value={currency}
            onChange={(e) => {
              setPage(1);
              setCurrency(e.target.value);
            }}
            className={`${adminInput} w-auto py-2 text-xs`}
          >
            <option value="INR">INR</option>
            <option value="USD">USD</option>
          </select>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      {selected && (
        <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="font-bold text-gray-900">Journal Entries</h2>
              <p className="font-mono text-xs text-gray-400">{selected.id}</p>
            </div>
            <button
              type="button"
              onClick={() => setSelected(null)}
              className="text-xs font-semibold text-gray-500 hover:text-gray-800"
            >
              Close
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-gray-100 bg-gray-50 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-2.5">Seq</th>
                  <th className="px-4 py-2.5">Account Code</th>
                  <th className="px-4 py-2.5">Side</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(selected.entries || []).map((entry) => (
                  <tr key={entry.id}>
                    <td className="px-4 py-2.5 text-gray-500">{entry.sequence}</td>
                    <td className="px-4 py-2.5 font-mono text-xs">{entry.account_code}</td>
                    <td className="px-4 py-2.5">
                      <AdminStatusBadge value={entry.side} />
                    </td>
                    <td className="px-4 py-2.5 text-right font-semibold">
                      {formatAdminMoney(entry.amount, selected.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
