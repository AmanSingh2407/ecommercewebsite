"use client";

import { useCallback, useEffect, useState } from "react";
import { Eye, X } from "lucide-react";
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

export default function AdminPayoutBatchesPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [tab, setTab] = useState("payouts");
  const [rows, setRows] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [currencyFilter, setCurrencyFilter] = useState("");
  const [vendorFilter, setVendorFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (currencyFilter) qs.set("currency", currencyFilter);
      if (vendorFilter.trim()) qs.set("vendor_id", vendorFilter.trim());

      const endpoint =
        tab === "payouts"
          ? `admin/finance/payouts/?${qs.toString()}`
          : `admin/finance/settlements/?${qs.toString()}`;

      const res = await apiRequest(endpoint, { method: "GET", authenticated: true });
      setRows(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, `Unable to load ${tab}.`));
    } finally {
      setLoading(false);
    }
  }, [tab, page, currencyFilter, vendorFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openDetail = async (row) => {
    setSelected(row);
    try {
      const endpoint =
        tab === "payouts"
          ? `admin/finance/payouts/${encodeURIComponent(row.id)}/`
          : `admin/finance/settlements/${encodeURIComponent(row.id)}/`;
      const detail = await apiRequest(endpoint, { method: "GET", authenticated: true });
      setSelected(detail);
    } catch (err) {
      showToast(formatAdminError(err, "Unable to load full record."), "error");
    }
  };

  const columns =
    tab === "payouts"
      ? [
          {
            key: "id",
            label: "Payout ID",
            render: (p) => <span className="font-mono text-xs text-gray-800">{p.id}</span>,
          },
          { key: "vendor_id", label: "Vendor ID", render: (p) => <span className="font-mono text-xs">{p.vendor_id}</span> },
          { key: "entity_code", label: "Entity" },
          {
            key: "amount",
            label: "Amount",
            render: (p) => <span className="font-semibold">{formatAdminMoney(p.amount, p.currency)}</span>,
          },
          { key: "status", label: "Status", render: (p) => <AdminStatusBadge value={p.status} /> },
          {
            key: "utr",
            label: "UTR",
            render: (p) => (p.utr_evidence_recorded ? "Recorded" : "Pending"),
          },
          { key: "recorded_at", label: "Recorded", render: (p) => formatAdminDate(p.recorded_at) },
          {
            key: "actions",
            label: "Details",
            align: "right",
            render: (p) => (
              <button
                type="button"
                onClick={() => openDetail(p)}
                className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
              >
                <Eye size={14} /> View
              </button>
            ),
          },
        ]
      : [
          {
            key: "id",
            label: "Settlement ID",
            render: (s) => <span className="font-mono text-xs text-gray-800">{s.id}</span>,
          },
          { key: "vendor_id", label: "Vendor ID", render: (s) => <span className="font-mono text-xs">{s.vendor_id}</span> },
          { key: "currency", label: "Currency" },
          {
            key: "amount",
            label: "Amount",
            render: (s) => (
              <span className="font-semibold">
                {formatAdminMoney(s.net_amount ?? s.amount ?? 0, s.currency)}
              </span>
            ),
          },
          { key: "status", label: "Status", render: (s) => <AdminStatusBadge value={s.status} /> },
          { key: "recorded_at", label: "Recorded", render: (s) => formatAdminDate(s.recorded_at || s.created_at) },
          {
            key: "actions",
            label: "Details",
            align: "right",
            render: (s) => (
              <button
                type="button"
                onClick={() => openDetail(s)}
                className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
              >
                <Eye size={14} /> View
              </button>
            ),
          },
        ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Payout Batches & Settlements"
        subtitle="Real vendor payouts and draft settlement batches from the seller finance ledger (replaces legacy customer payments view)."
        onRefresh={loadData}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadData} />

      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => {
            setPage(1);
            setTab("payouts");
          }}
          className={`rounded-xl px-4 py-2 text-sm font-semibold transition ${
            tab === "payouts"
              ? "bg-red-600 text-white"
              : "border border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
          }`}
        >
          Payouts
        </button>
        <button
          type="button"
          onClick={() => {
            setPage(1);
            setTab("settlements");
          }}
          className={`rounded-xl px-4 py-2 text-sm font-semibold transition ${
            tab === "settlements"
              ? "bg-red-600 text-white"
              : "border border-gray-200 bg-white text-gray-600 hover:bg-gray-50"
          }`}
        >
          Settlements
        </button>
      </div>

      <AdminDataTable
        columns={columns}
        rows={rows}
        loading={loading}
        emptyTitle={`No ${tab} recorded yet`}
        emptyDescription="Seller payout and settlement records appear here once financial execution policies are enabled."
        search={vendorFilter}
        onSearchChange={(val) => {
          setPage(1);
          setVendorFilter(val);
        }}
        searchPlaceholder="Filter by vendor UUID..."
        filters={
          <select
            value={currencyFilter}
            onChange={(e) => {
              setPage(1);
              setCurrencyFilter(e.target.value);
            }}
            className={`${adminInput} w-auto py-2 text-xs`}
          >
            <option value="">All Currencies</option>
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-xl rounded-2xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-start justify-between border-b border-gray-100 pb-3">
              <h2 className="text-lg font-bold text-gray-900">
                {tab === "payouts" ? "Payout Detail" : "Settlement Detail"}
              </h2>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close modal"
                className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100"
              >
                <X size={18} />
              </button>
            </div>
            <pre className="max-h-96 overflow-auto rounded-xl bg-gray-50 p-4 text-xs text-gray-700">
              {JSON.stringify(selected, null, 2)}
            </pre>
          </div>
        </div>
      )}

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
