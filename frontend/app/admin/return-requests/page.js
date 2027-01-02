"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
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
  useAdminToast,
} from "@/components/admin/AdminDataTable";

export default function AdminReturnRequestsPage() {
  const { toast, clearToast } = useAdminToast();

  const [rows, setRows] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const [pendingOnly, setPendingOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReturns = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "20" });
      if (statusFilter && !pendingOnly) qs.set("status", statusFilter);
      const path = pendingOnly ? `admin/returns/pending/?${qs.toString()}` : `admin/returns/?${qs.toString()}`;
      const res = await apiRequest(path, { method: "GET", authenticated: true });
      setRows(extractAdminList(res));
      setTotalCount(extractAdminCount(res));
    } catch (err) {
      setError(formatAdminError(err, "Unable to load return requests."));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter, pendingOnly]);

  useEffect(() => {
    loadReturns();
  }, [loadReturns]);

  const columns = [
    {
      key: "reference",
      label: "Reference",
      render: (r) => <span className="font-semibold text-gray-900">{r.reference || r.id}</span>,
    },
    { key: "suborder_number", label: "Suborder" },
    { key: "reason_code", label: "Reason", render: (r) => String(r.reason_code || "—").replace(/_/g, " ") },
    { key: "status", label: "Status", render: (r) => <AdminStatusBadge value={r.status} /> },
    { key: "requested_at", label: "Requested", render: (r) => formatAdminDate(r.requested_at || r.created_at) },
    {
      key: "actions",
      label: "Review",
      align: "right",
      render: (r) => (
        <div className="flex justify-end gap-2">
          <Link
            href={`/admin/return-detail/${encodeURIComponent(r.id)}`}
            className={`${adminBtnSecondary} px-3 py-1.5 text-xs`}
          >
            Review
          </Link>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title="Return Requests"
        subtitle="Review, approve, or reject customer return requests."
        onRefresh={loadReturns}
        refreshing={loading}
        actions={
          <Link href="/admin/return-qc-workflow" className={adminBtnSecondary}>
            Open QC Workflow
          </Link>
        }
      />

      <AdminErrorBanner message={error} onRetry={loadReturns} />

      <AdminDataTable
        columns={columns}
        rows={rows}
        loading={loading}
        emptyTitle="No return requests found"
        filters={
          <>
            <label className="flex items-center gap-2 text-xs font-semibold text-gray-600">
              <input
                type="checkbox"
                checked={pendingOnly}
                onChange={(e) => {
                  setPage(1);
                  setPendingOnly(e.target.checked);
                }}
                className="h-4 w-4 accent-red-600"
              />
              Pending only
            </label>
            <select
              value={statusFilter}
              disabled={pendingOnly}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              className={`${adminInput} w-auto py-2 text-xs`}
            >
              <option value="">All Statuses</option>
              <option value="REQUESTED">Requested</option>
              <option value="UNDER_REVIEW">Under Review</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
              <option value="PICKUP_SCHEDULED">Pickup Scheduled</option>
              <option value="RECEIVED">Received</option>
              <option value="INSPECTED">Inspected</option>
              <option value="COMPLETED">Completed</option>
            </select>
          </>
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
