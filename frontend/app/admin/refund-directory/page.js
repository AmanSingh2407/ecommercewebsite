"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import AdminDataTable, {
  AdminErrorBanner,
  AdminPageHeader,
  AdminStatusBadge,
  AdminToast,
  adminBtnDanger,
  adminBtnPrimary,
  adminBtnSecondary,
  adminBtnSuccess,
  adminInput,
  extractAdminCount,
  extractAdminList,
  formatAdminDate,
  formatAdminError,
  formatAdminMoney,
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminRefundDirectoryPage() {
  const { toast, showToast, clearToast } = useAdminToast();

  const [refunds, setRefunds] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadRefunds = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (statusFilter) qs.set("status", statusFilter);
      if (search.trim()) qs.set("search", search.trim());

      const res = await apiRequest(`payments/admin/refunds/?${qs.toString()}`, {
        method: "GET",
        authenticated: true,
      });
      setRefunds(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load refunds."));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, search]);

  useEffect(() => {
    loadRefunds();
  }, [loadRefunds]);

  const runAction = async (id, action, successMsg, body = {}) => {
    setBusy(true);
    try {
      await apiRequest(`payments/admin/refunds/${encodeURIComponent(id)}/${action}/`, {
        method: "POST",
        authenticated: true,
        body,
      });
      showToast(successMsg);
      await loadRefunds();
    } catch (err) {
      showToast(formatAdminError(err, "Refund action failed."), "error");
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    {
      key: "refund_number",
      label: "Refund",
      render: (r) => (
        <div>
          <p className="font-semibold text-gray-900">{r.refund_number || r.id}</p>
          <p className="text-xs text-gray-400">{r.reason || r.reason_code}</p>
        </div>
      ),
    },
    { key: "amount", label: "Amount", render: (r) => <span className="font-semibold">{formatAdminMoney(r.amount, r.currency)}</span> },
    { key: "status", label: "Status", render: (r) => <AdminStatusBadge value={r.status} /> },
    { key: "created_at", label: "Requested", render: (r) => formatAdminDate(r.created_at) },
    {
      key: "actions",
      label: "Actions",
      align: "right",
      render: (r) => (
        <div className="flex flex-wrap justify-end gap-1.5">
          {r.status === "REQUESTED" && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(r.id, "approve", "Refund approved.")}
                className={adminBtnSuccess}
              >
                Approve
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(r.id, "reject", "Refund rejected.")}
                className={adminBtnDanger}
              >
                Reject
              </button>
            </>
          )}
          {r.status === "APPROVED" && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(r.id, "execute", "Refund execution triggered.")}
                className={`${adminBtnPrimary} px-3 py-1.5 text-xs`}
              >
                Execute
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(r.id, "cancel", "Refund cancelled.")}
                className={adminBtnDanger}
              >
                Cancel
              </button>
            </>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => runAction(r.id, "reconcile", "Refund reconciled.")}
            className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
          >
            Reconcile
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Refunds Execution"
        subtitle="Approve, reject, cancel, execute, and reconcile marketplace payment refunds."
        onRefresh={loadRefunds}
        refreshing={loading}
      />

      <AdminErrorBanner message={error} onRetry={loadRefunds} />

      <AdminDataTable
        columns={columns}
        rows={refunds}
        loading={loading}
        emptyTitle="No refunds found"
        search={search}
        onSearchChange={(val) => {
          setPage(1);
          setSearch(val);
        }}
        searchPlaceholder="Search order number..."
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
            <option value="REQUESTED">Requested</option>
            <option value="APPROVED">Approved</option>
            <option value="PENDING">Pending</option>
            <option value="PROCESSED">Processed</option>
            <option value="REJECTED">Rejected</option>
            <option value="CANCELLED">Cancelled</option>
            <option value="FAILED">Failed</option>
          </select>
        }
        page={page}
        pageSize={20}
        totalCount={totalCount}
        onPageChange={setPage}
      />

      <AdminToast toast={toast} onClose={clearToast} />
    </div>
  );
}
